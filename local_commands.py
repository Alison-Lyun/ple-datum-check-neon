# Copyright 2027 Datum Check contributors. Apache-2.0.
"""Local workspace command handling. Never replay an opaque command."""
from taskbridge import TaskError, Cancelled

class LocalCommands:
    def __init__(self,session):
        self.session=session

    def __getattr__(self,key):
        return getattr(self.session,key)

    async def exec(self,command,timeout_sec=120):
        try:
            return await self.session.exec(command,timeout_sec=timeout_sec)
        except Cancelled as exc:
            # Optional specialists may catch Exception to permit a different tool.
            # A cancelled session must not reach any other tool.
            raise StopCommands(exc) from exc
        except TaskError:
            return dict(exit_code=125,timed_out=False,truncated=False,request_failed=True,
                        output='Workspace command failed. Inspect saved files before continuing.')

class StopCommands(BaseException):
    """Unwind optional routes, then restore the original protocol exception."""
