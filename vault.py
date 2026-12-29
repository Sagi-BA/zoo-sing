"""A visitor's own files (recording, upload, pet photo and the videos made from them), held in memory only.

A thread of the server deletes them when their time is up. It does not depend on the visitor's browser,
so closing the page changes nothing. Streamlit's own copies of uploaded files are deleted the same way."""
import logging,threading,time

_vaults=set()          # vaults that hold something
_uploads={}            # uploaded file still in Streamlit's memory -> when it was first seen
_lock=threading.Lock()
_ttl=600

class Vault:
    def __init__(self):
        self.data={}
        self.expires=None
        self.deleted=None      # changes each time files were deleted, so the screen can tell
        self.held=False        # the files are waiting in the queue: not deleted until it is done with them

    def touch(self,ttl):
        """Starts the time over."""
        global _ttl
        with _lock:
            _ttl=ttl
            self.expires=time.time()+ttl
            _vaults.add(self)

    def sweep(self):
        with _lock:
            if self.held or self.expires is None or time.time()<self.expires:return
            had=any(self.data.values())
            self.data.clear()
            self.expires=None
            _vaults.discard(self)
            if had:self.deleted=str(time.time_ns())

def _sweep_uploads():
    """An upload whose page was closed before it was read stays in Streamlit's memory; remove old ones."""
    from streamlit.runtime import exists,get_instance
    if not exists():return
    manager=get_instance().uploaded_file_mgr
    now,present=time.time(),set()
    for session,files in list(manager.file_storage.items()):
        for file_id in list(files):
            present.add(file_id)
            if now-_uploads.setdefault(file_id,now)>=_ttl:manager.remove_file(session,file_id)
    for file_id in set(_uploads)-present:_uploads.pop(file_id,None)

def _run():
    while True:
        time.sleep(min(10,max(1,_ttl/10)))
        try:
            for vault in list(_vaults):vault.sweep()
            _sweep_uploads()
        except Exception:
            logging.exception('deleting old files failed')

threading.Thread(target=_run,daemon=True,name='zoo-vault').start()
