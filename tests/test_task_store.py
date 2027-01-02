import threading
import time
import pytest
from instinct.core.task_store import TaskStore

def make_store(tmp_path):return TaskStore(str(tmp_path/"tasks.sqlite3"))
def test_enqueue_is_idempotent(tmp_path):
 s=make_store(tmp_path);a=s.enqueue("research",{"x":1},"same");b=s.enqueue("research",{"x":2},"same")
 assert a["id"]==b["id"] and a["payload_json"]==b["payload_json"]
def test_priority_order(tmp_path):
 s=make_store(tmp_path);low=s.enqueue("low",{},"low",priority=1);high=s.enqueue("high",{},"high",priority=10)
 assert s.claim_next("w")["id"]==high["id"]
def test_atomic_claim_allows_only_one_worker(tmp_path):
 s=make_store(tmp_path);t=s.enqueue("task",{},"unique");barrier=threading.Barrier(3);out=[]
 def claim(w):barrier.wait();out.append(s.claim_next(w))
 ts=[threading.Thread(target=claim,args=(f"w{i}",)) for i in range(2)]
 [t.start() for t in ts];barrier.wait();[t.join() for t in ts]
 assert sum(x is not None for x in out)==1
def test_expired_lease_is_reclaimed_and_old_owner_fenced(tmp_path):
 s=make_store(tmp_path);t=s.enqueue("task",{},"lease");old=s.claim_next("old",0.01)
 assert old
 time.sleep(0.02)
 assert s.recover_expired_leases()==1
 new=s.claim_next("new",30);assert new["lease_token"]>old["lease_token"]
 with pytest.raises(RuntimeError,match="lease lost"):s.finish_claim(t["id"],"old",old["lease_token"],result={"late":1})
 assert s.heartbeat(t["id"],"new",new["lease_token"],30)
def test_expired_task_fails_after_attempt_budget(tmp_path):
 s=make_store(tmp_path);s.enqueue("task",{},"once",max_attempts=1);s.claim_next("w",0.01)
 time.sleep(0.02)
 assert s.recover_expired_leases()==1 and s.list("failed")[0]["error"]=="Worker lease expired"
def test_legacy_recovery(tmp_path):
 s=make_store(tmp_path);t=s.enqueue("task",{},"legacy",max_attempts=2);s.transition(t["id"],"running")
 assert s.recover_interrupted()==1 and s.get(t["id"])["status"]=="queued"

def test_startup_recovery_does_not_steal_active_lease(tmp_path):
 s=make_store(tmp_path);task=s.enqueue("task",{},"active");claim=s.claim_next("worker-a",30)
 assert claim
 assert s.recover_interrupted()==0
 assert s.get(task["id"])["lease_owner"]=="worker-a"

def test_lifecycle_and_audit_are_preserved(tmp_path):
 s=make_store(tmp_path);t=s.enqueue("build",{"name":"demo"},"build")
 running=s.transition(t["id"],"running");assert running["attempts"]==1
 done=s.transition(t["id"],"succeeded",result={"ok":True})
 assert done["status"]=="succeeded" and '"ok": true' in done["result_json"]
 with pytest.raises(ValueError):s.transition(t["id"],"queued")
def test_invalid_transition_and_attempt_limit(tmp_path):
 s=make_store(tmp_path);t=s.enqueue("work",{},"attempt",max_attempts=1)
 with pytest.raises(ValueError):s.transition(t["id"],"succeeded")
 s.transition(t["id"],"running");s.transition(t["id"],"failed",error="failed")
 with pytest.raises(ValueError):s.transition(t["id"],"running")
