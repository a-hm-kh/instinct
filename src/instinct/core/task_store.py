"""Persistent prioritized task queue with atomic leases and fencing tokens."""
from __future__ import annotations
import json, uuid
from datetime import datetime, timedelta, timezone
from typing import Any
from instinct.storage.database import connect, initialize
_STATUSES={"queued","running","succeeded","failed","cancelled"}
def _now(): return datetime.now(timezone.utc)
def _stamp(v): return v.isoformat()
class TaskStore:
 def __init__(self,database_path:str): self.database_path=database_path; initialize(database_path)
 def enqueue(self,task_type:str,payload:dict[str,Any],idempotency_key:str,max_attempts:int=3,priority:int=0)->dict[str,Any]:
  if not isinstance(task_type,str) or not task_type.strip() or not isinstance(idempotency_key,str) or not idempotency_key.strip(): raise ValueError("task_type and idempotency_key must be non-empty")
  if max_attempts<1: raise ValueError("max_attempts must be at least 1")
  if not isinstance(priority,int) or isinstance(priority,bool): raise ValueError("priority must be an integer")
  now=_stamp(_now()); tid=str(uuid.uuid4()); data=json.dumps(payload,ensure_ascii=False,sort_keys=True)
  with connect(self.database_path) as c:
   c.execute("""INSERT OR IGNORE INTO tasks(id,idempotency_key,task_type,payload_json,status,max_attempts,created_at,updated_at,priority) VALUES(?,?,?,?,'queued',?,?,?,?)""",(tid,idempotency_key,task_type,data,max_attempts,now,now,priority))
   return dict(c.execute("SELECT * FROM tasks WHERE idempotency_key=?",(idempotency_key,)).fetchone())
 def get(self,task_id):
  with connect(self.database_path) as c:
   r=c.execute("SELECT * FROM tasks WHERE id=?",(task_id,)).fetchone(); return dict(r) if r else None
 def list(self,status=None):
  if status is not None and status not in _STATUSES: raise ValueError(f"Unknown status: {status}")
  with connect(self.database_path) as c:
   q="SELECT * FROM tasks"+(" WHERE status=?" if status else "")+" ORDER BY priority DESC,created_at ASC"
   return [dict(r) for r in c.execute(q,(status,) if status else ()).fetchall()]
 def claim_next(self,worker_id:str,lease_seconds:float=30.0):
  if not worker_id or lease_seconds<=0: raise ValueError("worker_id and positive lease_seconds are required")
  now=_now(); stamp=_stamp(now)
  with connect(self.database_path) as c:
   c.execute("BEGIN IMMEDIATE")
   r=c.execute("SELECT * FROM tasks WHERE status='queued' AND attempts<max_attempts ORDER BY priority DESC,created_at ASC LIMIT 1").fetchone()
   if r is None:return None
   token=r["lease_token"]+1
   n=c.execute("""UPDATE tasks SET status='running',attempts=attempts+1,lease_owner=?,lease_token=?,lease_expires_at=?,heartbeat_at=?,started_at=?,finished_at=NULL,error=NULL,updated_at=? WHERE id=? AND status='queued'""",(worker_id,token,_stamp(now+timedelta(seconds=lease_seconds)),stamp,stamp,stamp,r["id"])).rowcount
   if n!=1:return None
   c.execute("INSERT INTO audit_events(task_id,event_type,details_json,created_at) VALUES(?,'task.claimed',?,?)",(r["id"],json.dumps({"worker_id":worker_id,"lease_token":token}),stamp))
   return dict(c.execute("SELECT * FROM tasks WHERE id=?",(r["id"],)).fetchone())
 def heartbeat(self,task_id,worker_id,lease_token,lease_seconds=30.0):
  if lease_seconds<=0: raise ValueError("lease_seconds must be positive")
  now=_now()
  with connect(self.database_path) as c:
   n=c.execute("""UPDATE tasks SET heartbeat_at=?,lease_expires_at=?,updated_at=? WHERE id=? AND status='running' AND lease_owner=? AND lease_token=? AND lease_expires_at>?""",(_stamp(now),_stamp(now+timedelta(seconds=lease_seconds)),_stamp(now),task_id,worker_id,lease_token,_stamp(now))).rowcount
   return n==1
 def finish_claim(self,task_id,worker_id,lease_token,*,result=None,error=None):
  now=_stamp(_now()); status="failed" if error is not None else "succeeded"
  data=json.dumps(result,ensure_ascii=False,sort_keys=True) if result is not None else None
  with connect(self.database_path) as c:
   c.execute("BEGIN IMMEDIATE")
   n=c.execute("""UPDATE tasks SET status=?,result_json=COALESCE(?,result_json),error=?,updated_at=?,finished_at=?,lease_owner=NULL,lease_expires_at=NULL,heartbeat_at=NULL WHERE id=? AND status='running' AND lease_owner=? AND lease_token=? AND lease_expires_at>?""",(status,data,error,now,now,task_id,worker_id,lease_token,now)).rowcount
   if n!=1: raise RuntimeError("task lease lost or fenced; stale worker cannot finalize task")
   c.execute("INSERT INTO audit_events(task_id,event_type,details_json,created_at) VALUES(?,?,?,?)",(task_id,"task."+status,json.dumps({"worker_id":worker_id,"lease_token":lease_token}),now))
   return dict(c.execute("SELECT * FROM tasks WHERE id=?",(task_id,)).fetchone())
 def transition(self,task_id,new_status,*,result=None,error=None):
  if new_status not in _STATUSES: raise ValueError(f"Unknown status: {new_status}")
  now=_stamp(_now()); allowed={"queued":{"running","failed","cancelled"},"running":{"succeeded","failed","queued","cancelled"},"failed":{"queued"},"succeeded":set(),"cancelled":set()}
  with connect(self.database_path) as c:
   c.execute("BEGIN IMMEDIATE"); r=c.execute("SELECT * FROM tasks WHERE id=?",(task_id,)).fetchone()
   if r is None: raise KeyError(task_id)
   if new_status not in allowed[r["status"]]: raise ValueError(f"Invalid task transition: {r['status']} -> {new_status}")
   attempts=r["attempts"]+(new_status=="running")
   if attempts>r["max_attempts"]: raise ValueError("Task has reached its maximum attempts")
   finished=now if new_status in {"succeeded","failed","cancelled"} else None
   data=json.dumps(result,ensure_ascii=False,sort_keys=True) if result is not None else None
   c.execute("""UPDATE tasks SET status=?,attempts=?,result_json=COALESCE(?,result_json),error=?,updated_at=?,started_at=CASE WHEN ?='running' THEN ? ELSE started_at END,finished_at=?,lease_owner=NULL,lease_expires_at=NULL,heartbeat_at=NULL WHERE id=?""",(new_status,attempts,data,error,now,new_status,now,finished,task_id))
   c.execute("INSERT INTO audit_events(task_id,event_type,details_json,created_at) VALUES(?,?,?,?)",(task_id,"task."+new_status,json.dumps({"from":r["status"],"to":new_status}),now))
   return dict(c.execute("SELECT * FROM tasks WHERE id=?",(task_id,)).fetchone())
 def _recover(self,expired_only):
  now=_stamp(_now())
  with connect(self.database_path) as c:
   c.execute("BEGIN IMMEDIATE")
   q="SELECT id,attempts,max_attempts,lease_owner,lease_token FROM tasks WHERE status='running'"+(" AND lease_expires_at IS NOT NULL AND lease_expires_at<=?" if expired_only else " AND lease_owner IS NULL")
   rows=c.execute(q,(now,) if expired_only else ()).fetchall()
   for r in rows:
    status="queued" if r["attempts"]<r["max_attempts"] else "failed"
    error="Worker lease expired" if expired_only else "Recovered after interrupted execution"
    c.execute("""UPDATE tasks SET status=?,error=?,updated_at=?,finished_at=?,lease_owner=NULL,lease_token=lease_token+1,lease_expires_at=NULL,heartbeat_at=NULL WHERE id=?""",(status,error,now,now if status=="failed" else None,r["id"]))
    c.execute("INSERT INTO audit_events(task_id,event_type,details_json,created_at) VALUES(?,?,?,?)",(r["id"],"task.lease_expired" if expired_only else "task.recovered",json.dumps({"new_status":status,"old_owner":r["lease_owner"]}),now))
   return len(rows)
 def recover_interrupted(self): return self._recover(False)
 def recover_expired_leases(self): return self._recover(True)
