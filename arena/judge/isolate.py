"""Run a function in a new Python process, with a time limit that the code cannot ignore.

The final evaluation runs each backtest this way. There are three reasons:

- A strategy can change the state of the process, for example the settings of numpy or
  pandas. In a new process, one run cannot change the result of the subsequent run.
- The time limit in the process uses a signal. Python handles a signal only between two
  steps of Python code. Thus it cannot stop code that stays in a compiled library.
  The parent process can stop the child process at all times.
- If the strategy code stops the interpreter, only the child process stops.

The child is a new interpreter that runs this module as a program. It does not load the
main module of the parent process. Thus the result does not depend on the program that
started the evaluation.
"""

from __future__ import annotations

import os
import pickle
import signal
import subprocess
import sys
import tempfile
import time
import traceback
from collections.abc import Callable
from multiprocessing.connection import Connection
from pathlib import Path

from arena.engine.template import StrategyError
from arena.engine.template import StrategyTimeout

# Time for the child process to start, to load the market data, and to send its result.
GRACE_SECONDS = 120.0


def _child_main(payload_path: str, result_fd: int) -> None:
    """Run the function of the payload file and send the result to the parent process."""
    connection = Connection(result_fd, readable=False)
    try:
        with Path(payload_path).open("rb") as handle:
            function, args, kwargs = pickle.load(handle)  # noqa: S301  The parent process wrote this file.
        message: tuple = ("ok", function(*args, **kwargs))
    except StrategyError as error:
        message = ("strategy", type(error).__name__, str(error))
    except SystemExit as error:
        message = ("strategy", "StrategyError", f"The strategy code stopped the interpreter (exit code {error.code}).")
    except BaseException as error:  # noqa: BLE001  The parent process reports the error.
        message = ("error", f"{type(error).__name__}: {error}", traceback.format_exc())
    try:
        connection.send(message)
    except Exception as error:  # noqa: BLE001  For example a result that pickle cannot write.
        connection.send(("error", f"The result cannot go to the parent process: {type(error).__name__}: {error}", ""))
    finally:
        connection.close()


def _wait_for_exit(pid: int, seconds: float) -> None:
    """Wait until the child process ended, but do not release its process id.

    After its result, the child ends by itself. This wait lets it do that. The process
    id stays in use until the parent collects the child. Thus the signal to its process
    group, which comes after this wait, cannot go to a different program.
    """
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        try:
            if os.waitid(os.P_PID, pid, os.WEXITED | os.WNOHANG | os.WNOWAIT) is not None:
                return
        except (OSError, AttributeError):
            return
        time.sleep(0.02)


def _stop(process: subprocess.Popen) -> None:
    """Stop the child process and the programs that it started, then collect the child."""
    try:
        # The child is the leader of its own process group.
        os.killpg(process.pid, signal.SIGKILL)
    except (OSError, AttributeError):
        if process.poll() is None:
            process.kill()
    try:
        process.wait(10)
    except subprocess.TimeoutExpired:
        pass


def run_isolated(
    function: Callable[..., object],
    *args: object,
    hard_limit_seconds: float | None = None,
    **kwargs: object,
) -> object:
    """Call ``function(*args, **kwargs)`` in a new process and return its result.

    ``function`` must be a function of a module, because the child process imports it.
    A ``StrategyError`` of the function comes back as the same error. If the process
    does not give a result in ``hard_limit_seconds``, the parent stops it and raises
    ``StrategyTimeout``. If the process stops without a result, the error is a
    ``StrategyError``: the strategy code cannot run.
    """
    with tempfile.TemporaryDirectory(prefix="arena_isolate_") as temporary:
        payload = Path(temporary) / "payload.pickle"
        payload.write_bytes(pickle.dumps((function, args, kwargs)))
        read_fd, write_fd = os.pipe()
        try:
            process = subprocess.Popen(  # noqa: S603  The command is this interpreter and this module.
                [sys.executable, "-m", "arena.judge.isolate", str(payload), str(write_fd)],
                pass_fds=(write_fd,),
                stdin=subprocess.DEVNULL,
                start_new_session=True,
            )
        except BaseException:
            os.close(read_fd)
            raise
        finally:
            os.close(write_fd)
        receiver = Connection(read_fd, writable=False)
        received = False
        try:
            if not receiver.poll(hard_limit_seconds):
                raise StrategyTimeout(
                    f"The backtest process gave no result in {hard_limit_seconds:g} seconds. The platform stopped it.",
                )
            try:
                message = receiver.recv()
                received = True
            except EOFError:
                _stop(process)
                raise StrategyError(
                    f"The backtest process stopped without a result (exit code {process.returncode}).",
                ) from None
        finally:
            receiver.close()
            if received:
                _wait_for_exit(process.pid, 5.0)
            _stop(process)
    if message[0] == "ok":
        return message[1]
    if message[0] == "strategy":
        raise (StrategyTimeout if message[1] == "StrategyTimeout" else StrategyError)(message[2])
    raise RuntimeError(f"The backtest process failed: {message[1]}\n{message[2]}")


if __name__ == "__main__":
    _child_main(sys.argv[1], int(sys.argv[2]))
