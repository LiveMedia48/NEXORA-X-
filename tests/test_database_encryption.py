import sqlite3
import pytest
from pydantic import SecretStr
from nexora.storage import database

def test_default_database_connection_remains_sqlite(monkeypatch):
 monkeypatch.setattr(database.settings,"database_encryption_key",None)
 db=database.connect(":memory:")
 try: assert db.execute("PRAGMA user_version").fetchone()[0]==0
 finally: db.close()

def test_encryption_key_is_applied_as_hex_pragma(monkeypatch):
 statements=[]
 class Wrapped:
  def __init__(self,conn): self.conn=conn
  def execute(self,sql,*args):
   statements.append(sql)
   if sql.startswith("PRAGMA key") or sql.startswith("PRAGMA cipher_memory_security"): return self
   return self.conn.execute(sql,*args)
  def close(self): self.conn.close()
 class FakeModule:
  DatabaseError=sqlite3.DatabaseError
  @staticmethod
  def connect(*a,**kw): return Wrapped(sqlite3.connect(*a,**kw))
 monkeypatch.setattr(database,"sqlite3",FakeModule)
 monkeypatch.setattr(database.settings,"database_encryption_key",SecretStr("A"*32))
 db=database.connect(":memory:")
 try:
  assert any("PRAGMA key" in s and "41"*32 in s for s in statements)
  assert any("cipher_memory_security" in s for s in statements)
 finally: db.close()

def test_short_encryption_key_is_rejected(monkeypatch):
 monkeypatch.setattr(database,"sqlite3",sqlite3)
 monkeypatch.setattr(database.settings,"database_encryption_key",SecretStr("short"))
 with pytest.raises(RuntimeError,match="32 characters"): database.connect(":memory:")
