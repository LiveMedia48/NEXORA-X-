import json
import sys
import types
import pytest
from nexora.hardware import drivers
from nexora.technology_catalog import list_capabilities

def test_device_config_validates_domains_protocols_and_tcp_port():
 d=drivers.DeviceConfig.parse({"id":"plc-1","domain":"edge-iot","driver":"modbus-tcp","endpoint":"10.0.0.4","port":502})
 assert d.port==502 and d.unit_id==1
 with pytest.raises(ValueError): drivers.DeviceConfig.parse({"id":"bad","domain":"unknown","driver":"modbus-tcp","endpoint":"x","port":502})
 with pytest.raises(ValueError): drivers.DeviceConfig.parse({"id":"plc","domain":"edge-iot","driver":"modbus-tcp","endpoint":"x"})

def test_configured_devices_reject_duplicate_ids_and_large_configs(monkeypatch):
 monkeypatch.setenv("NEXORA_HARDWARE_DEVICES",json.dumps([
  {"id":"same","domain":"edge-iot","driver":"serial-json","endpoint":"COM3"},
  {"id":"same","domain":"nanotechnology","driver":"serial-json","endpoint":"COM4"}]))
 with pytest.raises(RuntimeError,match="unique"): drivers.configured_devices()
 monkeypatch.setenv("NEXORA_HARDWARE_DEVICES","[]")
 assert drivers.configured_devices()==[]

def test_serial_requires_explicit_device_path():
 with pytest.raises(ValueError): drivers.DeviceConfig.parse({"id":"s","domain":"edge-iot","driver":"serial-json","endpoint":"auto"})

def test_http_device_requires_tls():
 with pytest.raises(ValueError,match="HTTPS"): drivers.DeviceConfig.parse({"id":"edge","domain":"edge-iot","driver":"http-json","endpoint":"http://10.0.0.2"})

def test_scpi_query_allowlist_and_write_approval(monkeypatch):
 d=drivers.DeviceConfig.parse({"id":"psu","domain":"energy","driver":"scpi-tcp","endpoint":"10.0.0.5","port":5025,"settings":{"allow_writes":True,"allow_output_enable":True}})
 calls=[]
 monkeypatch.setattr(drivers.ScpiTcpDriver,"_exchange",lambda self,dev,cmd: calls.append(cmd) or "OK")
 driver=drivers.ScpiTcpDriver()
 assert driver.execute(d,"scpi",{"command":"*IDN?"},False)["response"]=="OK"
 with pytest.raises(ValueError,match="allow-listed"): driver.execute(d,"scpi",{"command":"SYST:REMOTE"},True)
 with pytest.raises(PermissionError): driver.execute(d,"scpi",{"command":"OUTP ON"},False)
 assert driver.execute(d,"scpi",{"command":"OUTP ON"},True)["response"]=="OK"
 assert calls==["*IDN?","OUTP ON"]

def test_modbus_writes_require_approval_and_bound_values(monkeypatch):
 d=drivers.DeviceConfig.parse({"id":"plc","domain":"edge-iot","driver":"modbus-tcp","endpoint":"10.0.0.4","port":502})
 class Reply:
  def isError(self): return False
  registers=[123]
 class Client:
  def __init__(self,*a,**k): pass
  def connect(self): return True
  def close(self): pass
  def read_holding_registers(self,*a,**k): return Reply()
  def read_input_registers(self,*a,**k): return Reply()
  def read_coils(self,*a,**k): return Reply()
  def write_registers(self,*a,**k): return Reply()
 monkeypatch.setattr(drivers.ModbusTcpDriver,"_client",lambda self,d:Client())
 impl=drivers.ModbusTcpDriver()
 assert impl.execute(d,"read_holding",{"address":0,"count":1},False)["data"]==[123]
 with pytest.raises(PermissionError): impl.execute(d,"write_registers",{"address":0,"values":[1]},False)

def test_opcua_node_allowlist_and_approval():
 d=drivers.DeviceConfig.parse({"id":"plc","domain":"energy","driver":"opcua","endpoint":"opc.tcp://10.0.0.3:4840","settings":{"node_allowlist":["ns=2;s=Pump.Speed"]}})
 impl=drivers.OpcUaDriver()
 with pytest.raises(PermissionError): impl.execute(d,"read",{"node_id":"ns=2;s=Pump.Other"},False)
 with pytest.raises(PermissionError): impl.execute(d,"write",{"node_id":"ns=2;s=Pump.Speed","value":3},False)

def test_device_registry_status_does_not_connect(monkeypatch):
 monkeypatch.setenv("NEXORA_HARDWARE_DEVICES",json.dumps([{"id":"robot","domain":"robotics","driver":"serial-json","endpoint":"COM4"}]))
 monkeypatch.setattr(drivers.SerialJsonDriver,"health",lambda *a: (_ for _ in ()).throw(AssertionError("must not connect")))
 assert drivers.device_status()[0]["connection"]=="not_checked"

def test_get_device_rejects_disabled(monkeypatch):
 monkeypatch.setenv("NEXORA_HARDWARE_DEVICES",json.dumps([{"id":"disabled","domain":"edge-iot","driver":"serial-json","endpoint":"COM3","enabled":False}]))
 with pytest.raises(KeyError): drivers.get_device("disabled")

def test_device_enabled_flag_must_be_boolean():
 with pytest.raises(ValueError,match="enabled must be boolean"):
  drivers.DeviceConfig.parse({"id":"bad","domain":"edge-iot","driver":"serial-json","endpoint":"COM3","enabled":"false"})

def test_tcp_scheme_is_normalized_to_host():
 d=drivers.DeviceConfig.parse({"id":"meter","domain":"energy","driver":"scpi-tcp","endpoint":"tcp://192.0.2.5:5025"})
 assert d.endpoint=="192.0.2.5" and d.port==5025

def test_mqtt_username_requires_password_reference():
 with pytest.raises(ValueError,match="password_env"):
  drivers.DeviceConfig.parse({"id":"broker","domain":"edge-iot","driver":"mqtt","endpoint":"mqtts://broker.example","settings":{"topic_prefix":"nexora/","username":"device"}})

def test_hardware_domain_allowlist_matches_catalog_and_pro_av_extension():
 assert drivers.DOMAINS - {"pro-av"} == {item["id"] for item in list_capabilities()}
 assert "pro-av" in drivers.DOMAINS
 for domain in drivers.DOMAINS:
  cfg=drivers.DeviceConfig.parse({"id":"device-"+domain,"domain":domain,"driver":"serial-json","endpoint":"COM3"})
  assert cfg.domain==domain

def test_modbus_write_requires_explicit_address_range(monkeypatch):
 d=drivers.DeviceConfig.parse({"id":"plc","domain":"edge-iot","driver":"modbus-tcp","endpoint":"10.0.0.4","port":502,
  "settings":{"allow_writes":True,"write_register_ranges":[[10,12]]}})
 class Reply:
  def isError(self): return False
 class Client:
  def connect(self): return True
  def close(self): pass
  def write_registers(self,*a,**k): return Reply()
 monkeypatch.setattr(drivers.ModbusTcpDriver,"_client",lambda self,dev:Client())
 impl=drivers.ModbusTcpDriver()
 assert impl.execute(d,"write_registers",{"address":10,"values":[1,2]},True)["operation"]=="write_registers"
 with pytest.raises(PermissionError,match="outside configured"):
  impl.execute(d,"write_registers",{"address":13,"values":[1]},True)

def test_scpi_setpoints_require_configured_limits(monkeypatch):
 d=drivers.DeviceConfig.parse({"id":"psu","domain":"energy","driver":"scpi-tcp","endpoint":"192.0.2.5","port":5025,
  "settings":{"allow_writes":True,"scpi_max_voltage":24.0}})
 monkeypatch.setattr(drivers.ScpiTcpDriver,"_exchange",lambda self,dev,cmd:"OK")
 impl=drivers.ScpiTcpDriver()
 with pytest.raises(PermissionError,match="scpi_max_current"):
  impl.execute(d,"scpi",{"command":"CURR 2"},True)
 assert impl.execute(d,"scpi",{"command":"VOLT 12"},True)["response"]=="OK"
 with pytest.raises(PermissionError,match="scpi_max_voltage"):
  impl.execute(d,"scpi",{"command":"VOLT 25"},True)

def test_scpi_output_enable_requires_separate_configuration(monkeypatch):
 d=drivers.DeviceConfig.parse({"id":"psu","domain":"energy","driver":"scpi-tcp","endpoint":"192.0.2.5","port":5025,
  "settings":{"allow_writes":True}})
 with pytest.raises(PermissionError,match="output enable"):
  drivers.ScpiTcpDriver().execute(d,"scpi",{"command":"OUTP ON"},True)

def test_hardware_devices_are_assigned_to_workspaces():
 d=drivers.DeviceConfig.parse({"id":"meter","domain":"energy","driver":"scpi-tcp","endpoint":"192.0.2.2","port":5025,"workspace_id":"workspace-a"})
 assert d.workspace_id=="workspace-a"
 assert drivers.DeviceConfig.parse({"id":"meter2","domain":"energy","driver":"scpi-tcp","endpoint":"192.0.2.2","port":5025}).workspace_id=="default"

def test_hardware_workspace_id_is_validated():
 with pytest.raises(ValueError,match="workspace_id"):
  drivers.DeviceConfig.parse({"id":"meter","domain":"energy","driver":"scpi-tcp","endpoint":"192.0.2.2","port":5025,"workspace_id":"bad value"})


def test_serial_write_requires_exact_command_allowlist_and_approval(monkeypatch):
 d=drivers.DeviceConfig.parse({"id":"arduino","domain":"edge-iot","driver":"serial-json","endpoint":"COM4",
  "settings":{"allow_writes":True,"command_allowlist":["set_led"]}})
 calls=[]
 monkeypatch.setattr(drivers.SerialJsonDriver,"_exchange",lambda self,dev,payload: calls.append(payload) or {"ok":True})
 impl=drivers.SerialJsonDriver()
 with pytest.raises(PermissionError,match="allowlist"):
  impl.execute(d,"command",{"command":"erase_flash","on":True},True)
 with pytest.raises(PermissionError,match="approval"):
  impl.execute(d,"command",{"command":"set_led","on":True},False)
 assert impl.execute(d,"command",{"command":"set_led","on":True},True)=={"ok":True}
 assert calls==[{"op":"command","payload":{"command":"set_led","on":True}}]


def test_serial_command_allowlist_is_validated():
 with pytest.raises(ValueError,match="command_allowlist"):
  drivers.DeviceConfig.parse({"id":"arduino","domain":"edge-iot","driver":"serial-json","endpoint":"COM4",
   "settings":{"command_allowlist":["set_led","set_led"]}})
 with pytest.raises(ValueError,match="command_allowlist"):
  drivers.DeviceConfig.parse({"id":"arduino","domain":"edge-iot","driver":"serial-json","endpoint":"COM4",
   "settings":{"command_allowlist":["set led"]}})


def test_mqtt_topic_prefix_enforces_path_boundary(monkeypatch):
 d=drivers.DeviceConfig.parse({"id":"broker","domain":"edge-iot","driver":"mqtt","endpoint":"mqtts://broker.example",
  "settings":{"topic_prefix":"nexora/energy/","allow_writes":True}})
 class Info:
  def wait_for_publish(self,timeout): pass
  def is_published(self): return True
 class Client:
  def publish(self,*args,**kwargs): return Info()
  def loop_stop(self): pass
  def disconnect(self): pass
 monkeypatch.setattr(drivers.MqttDriver,"_connect",lambda self,device:Client())
 impl=drivers.MqttDriver()
 with pytest.raises(ValueError,match="path segment"):
  impl.execute(d,"publish",{"topic":"nexora/energy-evil/temp","message":{"value":1}},True)
 assert impl.execute(d,"publish",{"topic":"nexora/energy/temp","message":{"value":1}},True)["published"] is True


def test_ble_gatt_read_and_write_allowlists(monkeypatch):
 d=drivers.DeviceConfig.parse({"id":"ble-sensor","domain":"edge-iot","driver":"ble-gatt",
  "endpoint":"AA:BB:CC:DD:EE:FF","settings":{"read_characteristics":["2A19"],"write_characteristics":["12345678-1234-1234-1234-123456789abc"],"allow_writes":True}})
 impl=drivers.BleGattDriver()
 calls=[]
 monkeypatch.setattr(impl,"_run",lambda dev,op,char=None,value=None: calls.append((op,char,value)) or ("64" if op=="read" else {"written":True,"bytes":1}))
 assert impl.execute(d,"read",{"characteristic":"2a19"},False)["value_hex"]=="64"
 with pytest.raises(PermissionError,match="allow-list"):
  impl.execute(d,"read",{"characteristic":"2A1A"},False)
 with pytest.raises(PermissionError,match="approval"):
  impl.execute(d,"write",{"characteristic":"12345678-1234-1234-1234-123456789abc","value_hex":"01"},False)
 assert impl.execute(d,"write",{"characteristic":"12345678-1234-1234-1234-123456789abc","value_hex":"01"},True)["result"]["written"]


def test_ble_gatt_requires_explicit_allowlists_and_address():
 with pytest.raises(ValueError,match="Bluetooth MAC"):
  drivers.DeviceConfig.parse({"id":"ble","domain":"edge-iot","driver":"ble-gatt","endpoint":"any-device"})
 with pytest.raises(PermissionError):
  d=drivers.DeviceConfig.parse({"id":"ble","domain":"edge-iot","driver":"ble-gatt","endpoint":"AA:BB:CC:DD:EE:FF"})
  drivers.BleGattDriver().execute(d,"read",{"characteristic":"2A19"},False)


def test_can_transmit_requires_approval_and_arbitration_id_allowlist(monkeypatch):
 d=drivers.DeviceConfig.parse({"id":"can-controller","domain":"robotics","driver":"can-bus","endpoint":"can0",
  "settings":{"interface":"virtual","tx_arbitration_ids":[291],"allow_writes":True}})
 class FakeBus:
  def __init__(self): self.sent=[]
  def send(self,msg,timeout): self.sent.append((msg,timeout))
  def shutdown(self): pass
 bus=FakeBus()
 class FakeMessage:
  def __init__(self,**kwargs):
   self.__dict__.update(kwargs)
   self.is_extended_id=kwargs["is_extended_id"]
 monkeypatch.setitem(sys.modules,"can",types.SimpleNamespace(Message=FakeMessage))
 monkeypatch.setattr(drivers.CanBusDriver,"_bus",lambda self,dev:bus)
 impl=drivers.CanBusDriver()
 with pytest.raises(PermissionError,match="approval"):
  impl.execute(d,"send",{"arbitration_id":291,"data":[1,2]},False)
 with pytest.raises(PermissionError,match="allow-list"):
  impl.execute(d,"send",{"arbitration_id":292,"data":[1]},True)
 result=impl.execute(d,"send",{"arbitration_id":291,"data":[1,2]},True)
 assert result["sent"] is True and len(bus.sent)==1


def test_can_frame_payload_and_configuration_are_bounded(monkeypatch):
 with pytest.raises(ValueError,match="tx_arbitration_ids"):
  drivers.DeviceConfig.parse({"id":"can","domain":"robotics","driver":"can-bus","endpoint":"can0",
   "settings":{"tx_arbitration_ids":[291,291]}})
 d=drivers.DeviceConfig.parse({"id":"can","domain":"robotics","driver":"can-bus","endpoint":"can0",
  "settings":{"interface":"virtual","tx_arbitration_ids":[291],"allow_writes":True}})
 class FakeBus:
  def send(self,msg,timeout): raise AssertionError("invalid data must be rejected before send")
  def shutdown(self): pass
 monkeypatch.setitem(sys.modules,"can",types.SimpleNamespace(Message=lambda **kwargs:kwargs))
 monkeypatch.setattr(drivers.CanBusDriver,"_bus",lambda self,dev:FakeBus())
 with pytest.raises(ValueError,match="0 to 8"):
  drivers.CanBusDriver().execute(d,"send",{"arbitration_id":291,"data":[1]*9},True)


def test_modbus_denied_write_does_not_open_transport(monkeypatch):
 d=drivers.DeviceConfig.parse({"id":"plc","domain":"edge-iot","driver":"modbus-tcp","endpoint":"192.0.2.10","port":502})
 opened=[]
 monkeypatch.setattr(drivers.ModbusTcpDriver,"_client",lambda self,device:opened.append(device))
 with pytest.raises(PermissionError):
  drivers.ModbusTcpDriver().execute(d,"write_registers",{"address":0,"values":[1]},False)
 assert opened==[]


def test_can_denied_transmit_does_not_open_bus(monkeypatch):
 d=drivers.DeviceConfig.parse({"id":"can","domain":"robotics","driver":"can-bus","endpoint":"can0",
  "settings":{"interface":"virtual","tx_arbitration_ids":[291],"allow_writes":True}})
 opened=[]
 monkeypatch.setattr(drivers.CanBusDriver,"_bus",lambda self,device:opened.append(device))
 with pytest.raises(PermissionError):
  drivers.CanBusDriver().execute(d,"send",{"arbitration_id":291,"data":[1]},False)
 assert opened==[]



def test_osc_udp_config_and_allowlist(monkeypatch):
 d = drivers.DeviceConfig.parse({
  "id":"osc-console","domain":"pro-av","driver":"osc-udp",
  "endpoint":"udp://192.0.2.20:9000",
  "settings":{"allow_writes":True,"address_allowlist":["/console/mute","/console/fader"]}
 })
 assert d.endpoint == "192.0.2.20" and d.port == 9000
 impl = drivers.OscUdpDriver()
 with pytest.raises(PermissionError, match="allow-list"):
  impl.execute(d,"send",{"address":"/system/shutdown","args":[]},True)
 with pytest.raises(PermissionError, match="approval"):
  impl.execute(d,"send",{"address":"/console/mute","args":[1]},False)


def test_artnet_packet_format_and_universe_allowlist(monkeypatch):
 d = drivers.DeviceConfig.parse({
  "id":"lighting-node","domain":"pro-av","driver":"artnet","endpoint":"192.0.2.30",
  "settings":{"allow_writes":True,"universe_allowlist":[0,1]}
 })
 assert d.port == 6454
 sent = {}
 class FakeSocket:
  def __enter__(self): return self
  def __exit__(self,*args): return False
  def settimeout(self,value): pass
  def sendto(self,packet,address):
   sent["packet"],sent["address"]=packet,address
   return len(packet)
 monkeypatch.setattr("socket.socket",lambda *args,**kwargs:FakeSocket())
 result=drivers.ArtNetDriver().execute(d,"send_dmx",{"universe":1,"values":[0,255]},True)
 assert result["delivery"]=="unconfirmed_udp_send"
 assert sent["packet"].startswith(b"Art-Net\x00")
 assert sent["packet"][8:10] == (0x5000).to_bytes(2,"little")
 assert sent["address"] == ("192.0.2.30",6454)
 with pytest.raises(PermissionError,match="universe"):
  drivers.ArtNetDriver().execute(d,"send_dmx",{"universe":2,"values":[0,0]},True)


def test_midi_requires_allowlisted_message_and_explicit_approval(monkeypatch):
 d=drivers.DeviceConfig.parse({
  "id":"midi-out","domain":"pro-av","driver":"midi","endpoint":"USB MIDI Interface",
  "settings":{"allow_writes":True,"message_allowlist":["control_change"]}
 })
 with pytest.raises(PermissionError,match="message type"):
  drivers.MidiDriver().execute(d,"send",{"type":"note_on","note":60,"velocity":100},True)
 with pytest.raises(PermissionError,match="approval"):
  drivers.MidiDriver().execute(d,"send",{"type":"control_change","control":7,"value":100},False)


def test_av_udp_delivery_is_never_reported_as_confirmed(monkeypatch):
 d=drivers.DeviceConfig.parse({
  "id":"lighting-node","domain":"pro-av","driver":"artnet","endpoint":"192.0.2.30",
  "settings":{"allow_writes":True,"universe_allowlist":[1]}
 })
 class FakeSocket:
  def __enter__(self): return self
  def __exit__(self,*args): return False
  def settimeout(self,value): pass
  def sendto(self,packet,address): return len(packet)
 monkeypatch.setattr("socket.socket",lambda *args,**kwargs:FakeSocket())
 monkeypatch.setattr(drivers,"get_device",lambda device_id:d)
 result=drivers.execute_device("lighting-node","send_dmx",{"universe":1,"values":[0,0]},True)
 assert result["executed"] is True
 assert result["hardware_connected"] is False
 assert result["delivery_confirmed"] is False



def test_osc_udp_sends_only_allowlisted_address(monkeypatch):
 d=drivers.DeviceConfig.parse({
  "id":"osc-console","domain":"pro-av","driver":"osc-udp",
  "endpoint":"udp://192.0.2.20:9000",
  "settings":{"allow_writes":True,"address_allowlist":["/console/mute"]}
 })
 calls={}
 class FakeClient:
  def __init__(self,host,port): calls["destination"]=(host,port)
  def send_message(self,address,args): calls["message"]=(address,args)
 package=types.ModuleType("pythonosc")
 package.__path__=[]
 udp=types.ModuleType("pythonosc.udp_client")
 udp.SimpleUDPClient=FakeClient
 monkeypatch.setitem(sys.modules,"pythonosc",package)
 monkeypatch.setitem(sys.modules,"pythonosc.udp_client",udp)
 result=drivers.OscUdpDriver().execute(d,"send",{"address":"/console/mute","args":[1,0]},True)
 assert calls["destination"]==("192.0.2.20",9000)
 assert calls["message"]==("/console/mute",[1,0])
 assert result["delivery"]=="unconfirmed_udp_send"


def test_midi_sends_to_only_the_configured_output(monkeypatch):
 d=drivers.DeviceConfig.parse({
  "id":"midi-out","domain":"pro-av","driver":"midi","endpoint":"USB MIDI Interface",
  "settings":{"allow_writes":True,"message_allowlist":["control_change"]}
 })
 calls={}
 class FakeMessage:
  def __init__(self,kind,**fields): calls["message"]=(kind,fields)
 class FakePort:
  def send(self,message): calls["sent"]=True
  def close(self): calls["closed"]=True
 def open_output(name):
  calls["port"]=name
  return FakePort()
 mido=types.ModuleType("mido")
 mido.Message=FakeMessage
 mido.open_output=open_output
 monkeypatch.setitem(sys.modules,"mido",mido)
 result=drivers.MidiDriver().execute(d,"send",{"type":"control_change","channel":0,"control":7,"value":100},True)
 assert calls["port"]=="USB MIDI Interface"
 assert calls["message"]==("control_change",{"channel":0,"control":7,"value":100})
 assert calls["sent"] and calls["closed"]
 assert result["delivery"]=="unconfirmed_local_output"


def test_pro_av_configuration_rejects_unsafe_destinations_and_allowlists():
 with pytest.raises(ValueError,match="OSC endpoint"):
  drivers.DeviceConfig.parse({"id":"osc","domain":"pro-av","driver":"osc-udp","endpoint":"http://127.0.0.1:9000","settings":{"address_allowlist":["/ok"]}})
 with pytest.raises(ValueError,match="universe_allowlist"):
  drivers.DeviceConfig.parse({"id":"art","domain":"pro-av","driver":"artnet","endpoint":"192.0.2.1","settings":{"universe_allowlist":[-1]}})
 with pytest.raises(ValueError,match="message_allowlist"):
  drivers.DeviceConfig.parse({"id":"midi","domain":"pro-av","driver":"midi","endpoint":"MIDI OUT","settings":{"message_allowlist":["system_exclusive"]}})



def test_sacn_e131_packet_layout_and_universe_allowlist(monkeypatch):
 d=drivers.DeviceConfig.parse({
  "id":"sacn-node","domain":"pro-av","driver":"sacn","endpoint":"239.255.0.1",
  "settings":{
   "allow_writes":True,
   "source_cid":"12345678-1234-5678-1234-567812345678",
   "source_name":"NEXORA-X test",
   "universe_allowlist":[1,2]
  }
 })
 assert d.port == 5568
 sent={}
 class FakeSocket:
  def __enter__(self): return self
  def __exit__(self,*args): return False
  def settimeout(self,value): pass
  def setsockopt(self,*args): pass
  def sendto(self,packet,address):
   sent["packet"],sent["address"]=packet,address
   return len(packet)
 monkeypatch.setattr("socket.socket",lambda *args,**kwargs:FakeSocket())
 result=drivers.SacnDriver().execute(d,"send_dmx",{"universe":2,"values":[0,255,128]},True)
 packet=sent["packet"]
 assert packet[4:16] == bytes.fromhex("4153432d45312e3137000000")
 assert packet[40:44] == (2).to_bytes(4,"big")
 assert packet[113:115] == (2).to_bytes(2,"big")
 assert packet[111] == 0
 assert len(packet) == 129
 assert result["delivery"] == "unconfirmed_udp_send"
 assert sent["address"] == ("239.255.0.1",5568)
 drivers.SacnDriver().execute(d,"send_dmx",{"universe":2,"values":[0]},True)
 assert sent["packet"][111] == 1
 with pytest.raises(PermissionError,match="universe"):
  drivers.SacnDriver().execute(d,"send_dmx",{"universe":3,"values":[0]},True)


def test_sacn_requires_source_cid_and_valid_universes():
 with pytest.raises(ValueError,match="source_cid"):
  drivers.DeviceConfig.parse({"id":"sacn","domain":"pro-av","driver":"sacn","endpoint":"239.255.0.1","settings":{"universe_allowlist":[1]}})
 with pytest.raises(ValueError,match="universe_allowlist"):
  drivers.DeviceConfig.parse({"id":"sacn","domain":"pro-av","driver":"sacn","endpoint":"239.255.0.1","settings":{"source_cid":"12345678-1234-5678-1234-567812345678","universe_allowlist":[0]}})



def test_write_classifier_distinguishes_read_and_write_operations(monkeypatch):
 monkeypatch.setenv("NEXORA_HARDWARE_DEVICES",json.dumps([
  {"id":"psu","domain":"energy","driver":"scpi-tcp","endpoint":"192.0.2.50","port":5025},
  {"id":"plc","domain":"edge-iot","driver":"modbus-tcp","endpoint":"192.0.2.51","port":502},
  {"id":"lighting","domain":"pro-av","driver":"artnet","endpoint":"192.0.2.52","settings":{"universe_allowlist":[1]}}
 ]))
 assert drivers.operation_requires_approval("psu","scpi",{"command":"*IDN?"}) is False
 assert drivers.operation_requires_approval("psu","scpi",{"command":"VOLT 12"}) is True
 assert drivers.operation_requires_approval("plc","read_holding",{"address":0}) is False
 assert drivers.operation_requires_approval("plc","write_registers",{"address":0,"values":[1]}) is True
 assert drivers.operation_requires_approval("lighting","send_dmx",{"universe":1,"values":[0,0]}) is True


def test_generic_network_transport_configuration():
    tcp = drivers.DeviceConfig.parse({
        "id": "wifi-controller", "domain": "edge-iot", "driver": "tcp-json",
        "endpoint": "192.0.2.20", "port": 9000,
        "settings": {"command_allowlist": ["status", "set_level"], "allow_writes": True}
    })
    udp = drivers.DeviceConfig.parse({
        "id": "ethernet-node", "domain": "edge-iot", "driver": "udp-json",
        "endpoint": "udp://192.0.2.21:9001",
        "settings": {"command_allowlist": ["set_level"], "allow_writes": True}
    })
    assert tcp.port == 9000 and tcp.endpoint == "192.0.2.20"
    assert udp.port == 9001 and udp.endpoint == "192.0.2.21"
    with pytest.raises(ValueError, match="command_allowlist"):
        drivers.DeviceConfig.parse({
            "id": "bad-network", "domain": "edge-iot", "driver": "tcp-json",
            "endpoint": "192.0.2.20", "port": 9000
        })


def test_tcp_json_driver_requires_approval_and_command_allowlist(monkeypatch):
    d = drivers.DeviceConfig.parse({
        "id": "tcp-controller", "domain": "edge-iot", "driver": "tcp-json",
        "endpoint": "192.0.2.30", "port": 9000,
        "settings": {"command_allowlist": ["set_level"], "allow_writes": True}
    })
    class FakeSocket:
        def __init__(self): self.sent = []
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def settimeout(self, value): pass
        def sendall(self, value): self.sent.append(value)
        def recv(self, size): return b'{"ok":true}\n'
    fake = FakeSocket()
    monkeypatch.setattr(drivers.socket, "create_connection", lambda *a, **k: fake)
    impl = drivers._DRIVER_IMPL["tcp-json"]
    with pytest.raises(PermissionError, match="approval"):
        impl.execute(d, "request", {"command": "set_level"}, False)
    with pytest.raises(PermissionError, match="allow-listed"):
        impl.execute(d, "request", {"command": "unknown"}, True)
    result = impl.execute(d, "request", {"command": "set_level", "data": {"value": 5}}, True)
    assert result["response"]["ok"] is True
    assert b'"set_level"' in fake.sent[0]


def test_udp_json_driver_never_claims_delivery(monkeypatch):
    d = drivers.DeviceConfig.parse({
        "id": "udp-node", "domain": "edge-iot", "driver": "udp-json",
        "endpoint": "192.0.2.31", "port": 9001,
        "settings": {"command_allowlist": ["notify"], "allow_writes": True}
    })
    class FakeSocket:
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def sendto(self, packet, address):
            assert address == ("192.0.2.31", 9001)
            return len(packet)
    monkeypatch.setattr(drivers.socket, "socket", lambda *a, **k: FakeSocket())
    result = drivers._DRIVER_IMPL["udp-json"].execute(
        d, "send", {"command": "notify"}, True
    )
    assert result["delivery"] == "unconfirmed_udp_send"


def test_bluetooth_rfcomm_requires_explicit_mac_and_channel():
    d = drivers.DeviceConfig.parse({
        "id": "bt-controller", "domain": "edge-iot", "driver": "bluetooth-rfcomm",
        "endpoint": "AA:BB:CC:DD:EE:FF",
        "settings": {"channel": 3, "command_allowlist": ["status"], "allow_writes": True}
    })
    assert d.port == 3
    with pytest.raises(ValueError, match="MAC address"):
        drivers.DeviceConfig.parse({
            "id": "bt-any", "domain": "edge-iot", "driver": "bluetooth-rfcomm",
            "endpoint": "unknown-device",
            "settings": {"command_allowlist": ["status"]}
        })


def test_usb_hid_requires_explicit_vid_pid_and_report_ids():
    d = drivers.DeviceConfig.parse({
        "id": "hid-controller", "domain": "edge-iot", "driver": "usb-hid",
        "endpoint": "1234:ABCD",
        "settings": {"report_length": 32, "write_report_ids": [1], "allow_writes": True}
    })
    assert d.settings["report_length"] == 32
    with pytest.raises(ValueError, match="vendor_id:product_id"):
        drivers.DeviceConfig.parse({
            "id": "hid-any", "domain": "edge-iot", "driver": "usb-hid",
            "endpoint": "any-usb-device"
        })


def test_video_capture_requires_explicit_opt_in():
    d = drivers.DeviceConfig.parse({
        "id": "hdmi-capture", "domain": "pro-av", "driver": "video-capture",
        "endpoint": "0", "settings": {"capture_enabled": False}
    })
    with pytest.raises(PermissionError, match="disabled"):
        drivers._DRIVER_IMPL["video-capture"]._open(d)


def test_audio_input_requires_explicit_capture_opt_in():
    d = drivers.DeviceConfig.parse({
        "id": "usb-audio-in", "domain": "pro-av", "driver": "audio-input",
        "endpoint": "2", "settings": {"capture_enabled": False, "channels": 2}
    })
    with pytest.raises(PermissionError, match="disabled"):
        drivers._DRIVER_IMPL["audio-input"].execute(d, "input_meter", {}, False)


def test_bluetooth_rfcomm_request_uses_only_configured_command(monkeypatch):
    from nexora.hardware import transports
    d = drivers.DeviceConfig.parse({
        "id": "bt-controller", "domain": "edge-iot", "driver": "bluetooth-rfcomm",
        "endpoint": "AA:BB:CC:DD:EE:FF",
        "settings": {"channel": 2, "command_allowlist": ["status"], "allow_writes": True}
    })
    class FakeSocket:
        def settimeout(self, value): pass
        def connect(self, address): assert address == ("AA:BB:CC:DD:EE:FF", 2)
        def sendall(self, packet): assert b'"status"' in packet
        def recv(self, size): return b'{"ready":true}\n'
        def close(self): pass
    monkeypatch.setattr(transports.BluetoothRfcommDriver, "_socket", lambda self: FakeSocket())
    result = transports.BluetoothRfcommDriver().execute(d, "request", {"command": "status"}, True)
    assert result["response"]["ready"] is True


def test_usb_hid_mocked_read_and_approved_write(monkeypatch):
    class FakeHidDevice:
        def __init__(self): self.writes = []
        def open(self, *args): assert args[:2] == (0x1234, 0xABCD)
        def read(self, length, timeout): return [1, 2, 3]
        def write(self, data): self.writes.append(data); return len(data)
        def close(self): pass
    fake = FakeHidDevice()
    monkeypatch.setitem(sys.modules, "hid", types.SimpleNamespace(device=lambda: fake))
    d = drivers.DeviceConfig.parse({
        "id": "hid-panel", "domain": "pro-av", "driver": "usb-hid",
        "endpoint": "1234:ABCD",
        "settings": {"report_length": 8, "write_report_ids": [1], "allow_writes": True}
    })
    impl = drivers._DRIVER_IMPL["usb-hid"]
    assert impl.execute(d, "read_report", {}, False)["data"] == [1, 2, 3]
    with pytest.raises(PermissionError, match="approval"):
        impl.execute(d, "write_report", {"report_id": 1, "data": [7]}, False)
    assert impl.execute(d, "write_report", {"report_id": 1, "data": [7]}, True)["bytes_written"] == 2
    with pytest.raises(PermissionError, match="allow-listed"):
        impl.execute(d, "write_report", {"report_id": 2, "data": [7]}, True)


def test_video_capture_metadata_uses_mocked_uvc_device(monkeypatch):
    class Frame:
        shape = (720, 1280, 3)
    class FakeCapture:
        def __init__(self, source): assert source == 0
        def isOpened(self): return True
        def get(self, key): return 1280 if key == 3 else 720
        def read(self): return True, Frame()
        def release(self): pass
    monkeypatch.setitem(sys.modules, "cv2", types.SimpleNamespace(VideoCapture=FakeCapture))
    d = drivers.DeviceConfig.parse({
        "id": "hdmi-capture", "domain": "pro-av", "driver": "video-capture",
        "endpoint": "0", "settings": {"capture_enabled": True}
    })
    result = drivers._DRIVER_IMPL["video-capture"].execute(d, "capture_metadata", {}, False)
    assert result["width"] == 1280 and result["height"] == 720


def test_audio_input_meter_uses_mocked_input_and_never_plays(monkeypatch):
    class FakeSamples:
        shape = (1600, 1)
        def reshape(self, *_): return [0.5, 0.5, -0.5, -0.5]
    class FakeSoundDevice:
        def query_devices(self, index):
            assert index == 2
            return {"max_input_channels": 2, "default_samplerate": 16000, "name": "USB Interface"}
        def rec(self, *args, **kwargs):
            assert kwargs["device"] == 2 and kwargs["blocking"] is True
            return FakeSamples()
    monkeypatch.setitem(sys.modules, "sounddevice", FakeSoundDevice())
    d = drivers.DeviceConfig.parse({
        "id": "usb-audio", "domain": "pro-av", "driver": "audio-input",
        "endpoint": "2", "settings": {"capture_enabled": True, "channels": 1}
    })
    result = drivers._DRIVER_IMPL["audio-input"].execute(
        d, "input_meter", {"duration_seconds": 0.1}, False
    )
    assert result["rms"] == 0.5


def test_usb_hid_denied_write_does_not_open_device(monkeypatch):
    d = drivers.DeviceConfig.parse({
        "id": "hid-safe", "domain": "edge-iot", "driver": "usb-hid",
        "endpoint": "1234:ABCD",
        "settings": {"write_report_ids": [1], "allow_writes": True}
    })
    opened = []
    monkeypatch.setattr(drivers._DRIVER_IMPL["usb-hid"], "_open",
                        lambda device: opened.append(device))
    with pytest.raises(PermissionError, match="approval"):
        drivers._DRIVER_IMPL["usb-hid"].execute(
            d, "write_report", {"report_id": 1, "data": [1]}, False
        )
    assert opened == []


def test_network_read_only_commands_do_not_require_write_approval(monkeypatch):
    d = drivers.DeviceConfig.parse({
        "id": "tcp-readonly", "domain": "edge-iot", "driver": "tcp-json",
        "endpoint": "192.0.2.45", "port": 9000,
        "settings": {
            "command_allowlist": ["status", "set_level"],
            "read_only_commands": ["status"],
            "allow_writes": True
        }
    })
    class FakeSocket:
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def settimeout(self, value): pass
        def sendall(self, packet): assert b'"status"' in packet
        def recv(self, size): return b'{"online":true}\n'
    monkeypatch.setattr(drivers.socket, "create_connection", lambda *a, **k: FakeSocket())
    result = drivers._DRIVER_IMPL["tcp-json"].execute(
        d, "request", {"command": "status"}, False
    )
    assert result["response"]["online"] is True
    with pytest.raises(PermissionError, match="approval"):
        drivers._DRIVER_IMPL["tcp-json"].execute(
            d, "request", {"command": "set_level"}, False
        )
    with pytest.raises(ValueError, match="read_only_commands"):
        drivers.DeviceConfig.parse({
            "id": "tcp-invalid-ro", "domain": "edge-iot", "driver": "tcp-json",
            "endpoint": "192.0.2.46", "port": 9000,
            "settings": {"command_allowlist": ["status"], "read_only_commands": ["write"]}
        })


def test_udp_json_rejects_non_object_and_non_finite_payload_before_sending(monkeypatch):
    d = drivers.DeviceConfig.parse({
        "id": "udp-strict", "domain": "edge-iot", "driver": "udp-json",
        "endpoint": "192.0.2.32", "port": 9002,
        "settings": {"command_allowlist": ["notify"], "allow_writes": True}
    })
    sent = []
    class FakeSocket:
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def sendto(self, packet, address):
            sent.append(packet)
            return len(packet)
    monkeypatch.setattr(drivers.socket, "socket", lambda *a, **k: FakeSocket())
    impl = drivers._DRIVER_IMPL["udp-json"]
    with pytest.raises(ValueError, match="object"):
        impl.execute(d, "send", {"command": "notify", "data": [1, 2]}, True)
    with pytest.raises(ValueError, match="finite JSON"):
        impl.execute(d, "send", {"command": "notify", "data": {"level": float("nan")}}, True)
    assert sent == []


def test_bluetooth_rfcomm_rejects_duplicate_command_allowlist_and_read_only_unknown():
    base = {
        "id": "bt-invalid", "domain": "edge-iot", "driver": "bluetooth-rfcomm",
        "endpoint": "AA:BB:CC:DD:EE:FF"
    }
    with pytest.raises(ValueError, match="unique identifiers"):
        drivers.DeviceConfig.parse({**base, "settings": {"command_allowlist": ["status", "status"]}})
    with pytest.raises(ValueError, match="unique subset"):
        drivers.DeviceConfig.parse({**base, "settings": {
            "command_allowlist": ["status"], "read_only_commands": ["unknown"]
        }})


def test_bluetooth_rfcomm_reads_fragmented_json_line(monkeypatch):
    from nexora.hardware import transports
    d = drivers.DeviceConfig.parse({
        "id": "bt-fragmented", "domain": "edge-iot", "driver": "bluetooth-rfcomm",
        "endpoint": "AA:BB:CC:DD:EE:FF",
        "settings": {"channel": 2, "command_allowlist": ["status"], "read_only_commands": ["status"]}
    })
    class FakeSocket:
        def __init__(self): self.chunks = iter([b'{"ready":', b'true}', b'\n'])
        def settimeout(self, value): pass
        def connect(self, address): pass
        def sendall(self, packet): pass
        def recv(self, size): return next(self.chunks, b"")
        def close(self): pass
    monkeypatch.setattr(transports.BluetoothRfcommDriver, "_socket", lambda self: FakeSocket())
    result = transports.BluetoothRfcommDriver().execute(d, "request", {"command": "status"}, False)
    assert result["response"] == {"ready": True}


def test_udp_json_read_only_command_skips_write_approval(monkeypatch):
    d = drivers.DeviceConfig.parse({
        "id": "udp-readonly", "domain": "edge-iot", "driver": "udp-json",
        "endpoint": "192.0.2.33", "port": 9003,
        "settings": {
            "command_allowlist": ["status", "set_level"],
            "read_only_commands": ["status"],
            "allow_writes": True
        }
    })
    sent = []
    class FakeSocket:
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def sendto(self, packet, address):
            sent.append(packet)
            return len(packet)
    monkeypatch.setattr(drivers.socket, "socket", lambda *a, **k: FakeSocket())
    impl = drivers._DRIVER_IMPL["udp-json"]
    assert impl.execute(d, "send", {"command": "status"}, False)["delivery"] == "unconfirmed_udp_send"
    with pytest.raises(PermissionError, match="approval"):
        impl.execute(d, "send", {"command": "set_level"}, False)
    assert len(sent) == 1


def test_tcp_json_reads_fragmented_newline_terminated_response(monkeypatch):
    from nexora.hardware import transports
    d = drivers.DeviceConfig.parse({
        "id": "tcp-fragmented", "domain": "edge-iot", "driver": "tcp-json",
        "endpoint": "127.0.0.1", "port": 9004,
        "settings": {"command_allowlist": ["status"], "read_only_commands": ["status"]}
    })
    class FakeSocket:
        def __init__(self): self.chunks = iter([b'{"ready":', b'true}', b'\n'])
        def __enter__(self): return self
        def __exit__(self, *args): return False
        def settimeout(self, value): pass
        def sendall(self, packet): pass
        def recv(self, size): return next(self.chunks, b"")
    monkeypatch.setattr(transports.socket, "create_connection", lambda *a, **k: FakeSocket())
    result = transports.TcpJsonDriver().execute(d, "request", {"command": "status"}, False)
    assert result["response"] == {"ready": True}


def test_tcp_json_rejects_non_finite_payload_and_unterminated_response(monkeypatch):
    from nexora.hardware import transports
    d = drivers.DeviceConfig.parse({
        "id": "tcp-invalid", "domain": "edge-iot", "driver": "tcp-json",
        "endpoint": "127.0.0.1", "port": 9005,
        "settings": {"command_allowlist": ["status"], "read_only_commands": ["status"]}
    })
    opened = []
    class FakeSocket:
        def __enter__(self): return self
        def __exit__(self, *args): return False
        def settimeout(self, value): pass
        def sendall(self, packet): pass
        def recv(self, size): return b'{"ready":true}'
    monkeypatch.setattr(transports.socket, "create_connection",
                        lambda *a, **k: opened.append(True) or FakeSocket())
    with pytest.raises(ValueError, match="finite JSON"):
        transports.TcpJsonDriver().execute(
            d, "request", {"command": "status", "data": {"value": float("nan")}}, False
        )
    assert opened == []
    with pytest.raises(drivers.HardwareError, match="unterminated"):
        transports.TcpJsonDriver().execute(d, "request", {"command": "status"}, False)
