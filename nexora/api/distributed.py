"""Authenticated API for remote NEXORA-X client and worker nodes."""
from fastapi import APIRouter,HTTPException,Request
from pydantic import BaseModel,ConfigDict,Field
from nexora.distributed.registry import node_registry
router=APIRouter(prefix="/api/v1/distributed",tags=["distributed"])
class NodeEnrollment(BaseModel):
    model_config=ConfigDict(extra="forbid")
    node_name:str=Field(min_length=1,max_length=128)
    platform:str=Field(min_length=1,max_length=80)
    architecture:str=Field(min_length=1,max_length=80)
    roles:list[str]=Field(default_factory=lambda:["client"],max_length=3)
    capabilities:list[str]=Field(default_factory=list,max_length=100)
class NodeHeartbeat(BaseModel):
    model_config=ConfigDict(extra="forbid")
    cpu_percent:float|None=Field(default=None,ge=0,le=100)
    memory_percent:float|None=Field(default=None,ge=0,le=100)
    storage_free_bytes:int|None=Field(default=None,ge=0)
    network_rx_bytes:int|None=Field(default=None,ge=0)
    network_tx_bytes:int|None=Field(default=None,ge=0)
def principal(request):
    value=getattr(request.state,"principal",None)
    if not value:raise HTTPException(401,"Authenticated user required")
    return value
def admin(request):
    value=principal(request)
    if value.get("role")!="admin":raise HTTPException(403,"admin role required")
    return value
@router.post("/nodes/enroll",status_code=201)
def enroll_node(payload:NodeEnrollment,request:Request):
    user=admin(request)
    try:return node_registry.enroll(workspace_id=str(user.get("workspace_id") or "default"),**payload.model_dump())
    except ValueError as exc:raise HTTPException(422,str(exc)) from exc
@router.post("/nodes/heartbeat")
def node_heartbeat(payload:NodeHeartbeat,request:Request):
    header=request.headers.get("authorization",""); token=header[7:] if header.startswith("Bearer ") else ""
    node=node_registry.authenticate(token)
    if node is None:raise HTTPException(401,"Valid node bearer token required")
    if not node_registry.heartbeat(node["node_id"],payload.model_dump()):raise HTTPException(401,"Node registration is no longer active")
    return {"status":"online","node_id":node["node_id"]}
@router.get("/nodes")
def list_nodes(request:Request):
    user=principal(request); items=node_registry.list_nodes(str(user.get("workspace_id") or "default"))
    return {"count":len(items),"items":items}
@router.delete("/nodes/{node_id}")
def revoke_node(node_id:str,request:Request):
    user=admin(request)
    if not node_registry.revoke(str(user.get("workspace_id") or "default"),node_id):raise HTTPException(404,"Node not found")
    return {"status":"revoked","node_id":node_id}
