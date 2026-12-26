import sys
from types import SimpleNamespace
import pytest
from nexora.hardware.intelligence import j1939


def test_j1939_decoder_reads_only_allowlisted_extended_frame_signals(tmp_path,monkeypatch):
    dbc=tmp_path/"vehicle.dbc";dbc.write_text("VERSION test")
    seen={}
    class Bus:
        def __init__(self,**kwargs): seen["bus_kwargs"]=kwargs;self.calls=0
        def recv(self,timeout):
            self.calls+=1
            if self.calls==1:
                return SimpleNamespace(is_extended_id=True,arbitration_id=0x18F00400,data=b"\x01")
            if self.calls==2:
                return SimpleNamespace(is_extended_id=False,arbitration_id=0x123,data=b"\x02")
            return None
        def shutdown(self): seen["shutdown"]=True
    class Database:
        def decode_message(self,frame_id,data,decode_choices=False):
            return {"EngineSpeed":1850,"CoolantTemp":84.5,"PrivateSignal":999}
    monkeypatch.setitem(sys.modules,"can",SimpleNamespace(Bus=Bus))
    monkeypatch.setitem(sys.modules,"cantools",SimpleNamespace(database=SimpleNamespace(load_file=lambda *a,**k:Database())))
    result=j1939.decode_j1939_signals(channel="can0",dbc_path=str(dbc),
        signal_allowlist=["EngineSpeed","CoolantTemp"],timeout_seconds=.1,max_frames=2)
    assert result["metrics"]=={"EngineSpeed":1850.0,"CoolantTemp":84.5}
    assert result["read_only"] is True and result["frames_received"]==2
    assert seen["shutdown"] is True
    assert seen["bus_kwargs"]["receive_own_messages"] is False


def test_j1939_decoder_rejects_invalid_signal_allowlist(tmp_path):
    dbc=tmp_path/"vehicle.dbc";dbc.write_text("test")
    with pytest.raises(ValueError,match="signal_allowlist"):
        j1939.decode_j1939_signals(channel="can0",dbc_path=str(dbc),signal_allowlist=[])


def test_j1939_decoder_rejects_missing_dbc(tmp_path):
    with pytest.raises(ValueError,match="DBC"):
        j1939.decode_j1939_signals(channel="can0",dbc_path=str(tmp_path/"missing.dbc"),
                                   signal_allowlist=["EngineSpeed"])
