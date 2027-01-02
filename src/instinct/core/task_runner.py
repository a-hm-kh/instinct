"""Trusted lease-aware task dispatcher."""
from __future__ import annotations
import json, threading
from dataclasses import dataclass
from typing import Any
from instinct.adapters.principal_registry import PrincipalAdapterRegistry
from instinct.auth.identity import AgentIdentityRegistry
from instinct.core.task_store import TaskStore
@dataclass(frozen=True)
class TaskRoute:
 task_type:str; agent_id:str; adapter:str; operation:str
 def __post_init__(self):
  if not all(isinstance(v,str) and v.strip() for v in (self.task_type,self.agent_id,self.adapter,self.operation)): raise ValueError("task route fields must be non-empty strings")
class TaskRunner:
 def __init__(self,store:TaskStore,adapters:PrincipalAdapterRegistry,identities:AgentIdentityRegistry):
  self._store,self._adapters,self._identities=store,adapters,identities; self._routes={}
 def register_route(self,route:TaskRoute):
  if route.task_type in self._routes: raise ValueError(f"task route already registered: {route.task_type}")
  self._routes[route.task_type]=route
 def _execute(self,task,worker_id=None):
  route=self._routes.get(task["task_type"])
  if route is None:
   error="PermissionError: task type has no trusted execution route"
   return self._store.finish_claim(task["id"],worker_id,task["lease_token"],error=error) if worker_id else self._store.transition(task["id"],"failed",error=error)
  try:
   payload=json.loads(task["payload_json"])
   if not isinstance(payload,dict): raise ValueError("task payload must be a JSON object")
   approval_id=payload.pop("_approval_id",None)
   if approval_id is not None and not isinstance(approval_id,str): raise ValueError("_approval_id must be a string")
   principal=self._identities.issue(route.agent_id)
   result=self._adapters.invoke(principal,route.adapter,route.operation,payload,approval_id)
   if result is None: result={"ok":True}
   if not isinstance(result,dict): raise ValueError("task handlers must return a JSON object")
   return self._store.finish_claim(task["id"],worker_id,task["lease_token"],result=result) if worker_id else self._store.transition(task["id"],"succeeded",result=result)
  except Exception as exc:
   error=f"{type(exc).__name__}: {str(exc)[:1000]}"
   return self._store.finish_claim(task["id"],worker_id,task["lease_token"],error=error) if worker_id else self._store.transition(task["id"],"failed",error=error)
 def run_task(self,task_id):
  task=self._store.get(task_id)
  if task is None: raise KeyError(task_id)
  if task["status"]!="queued": return task
  try: running=self._store.transition(task_id,"running")
  except ValueError: return self._store.get(task_id) or task
  return self._execute(running)
 def run_claimed(self,task,worker_id,lease_seconds=30.0):
  stop=threading.Event()
  def renew():
   interval=max(0.05,lease_seconds/3)
   while not stop.wait(interval):
    if not self._store.heartbeat(task["id"],worker_id,task["lease_token"],lease_seconds):
     return
  heartbeat=threading.Thread(target=renew,daemon=True,name="instinct-task-heartbeat")
  heartbeat.start()
  try:return self._execute(task,worker_id)
  finally:
   stop.set();heartbeat.join(timeout=max(0.1,lease_seconds/3))
 def run_next(self,worker_id="worker-default",lease_seconds=30.0):
  self._store.recover_expired_leases()
  task=self._store.claim_next(worker_id,lease_seconds)
  return None if task is None else self.run_claimed(task,worker_id,lease_seconds)
