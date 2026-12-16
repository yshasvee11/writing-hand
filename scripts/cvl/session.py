"""Pace work by measured wall time and checkpoint every completed case."""
import json
import subprocess
import time

if __package__:
    from .report import capacity, checkpoint, reports
else:
    from report import capacity, checkpoint, reports


def publish(store, rows, total):
    store.write("index.json", json.dumps(rows, allow_nan=False).encode())
    for name, data in reports(list(rows.values()), total).items():
        store.write(name, data)


def evaluate_queue(store, rows, cases, run_id, work, deadline, runtime_python, upstream, gpu):
    pending = [case for case in cases if case["case"] not in rows]
    if not pending or not capacity(deadline - time.monotonic(), []):
        return
    cmd = [runtime_python, "-u", work / "scripts/cvl/worker.py", work, upstream, "cuda"]
    process = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                               text=True, encoding="utf8", bufsize=1)
    durations = []
    try:
        if process.stdout.readline().strip() != "READY":
            raise RuntimeError("Model startup failed. Check the worker log above.")
        for case in pending:
            if capacity(deadline - time.monotonic(), durations) < 1:
                print("Stopping with time reserved for reports.")
                break
            start = time.monotonic()
            process.stdin.write(json.dumps(case) + "\n")
            process.stdin.flush()
            reply = process.stdout.readline()
            if not reply:
                raise RuntimeError("Inference stopped. Run all again to resume from the last saved line.")
            row, name = json.loads(reply)
            if any(row[k] != v for k, v in case.items()):
                raise RuntimeError("Unexpected worker result.")
            row.update(run_id=run_id, gpu=gpu)
            key = row["case"]
            png = checkpoint(row, (work / name).read_bytes())
            checksum = store.write(key + ".png", png)
            rows[key] = dict(row, png_md5=checksum)
            n = len(durations) + 1
            if n % 10 == 0:
                publish(store, rows, len(cases))
            durations.append(time.monotonic() - start)
            if n <= 3 or n % 10 == 0:
                left = deadline - time.monotonic()
                estimate = min(capacity(left, durations), len(cases) - len(rows))
                print(f"{len(rows)}/{len(cases)} saved • {key} • "
                      f"{max(0, left) / 60:.1f} min left • about {estimate} more lines", flush=True)
    finally:
        if process.poll() is None:
            process.terminate()
        process.wait(timeout=20)
        process.stdin.close()
        process.stdout.close()
