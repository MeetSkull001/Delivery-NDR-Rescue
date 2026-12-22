"""Deterministic, local-only benchmark. Leaves the practice database untouched."""

import json
import os
import statistics
import timeit

import server


def measure(label, function, iterations=50):
    result = function()
    samples = timeit.repeat(function, number=iterations, repeat=7)
    print(f"{label:26} {statistics.median(samples)*1000/iterations:9.4f} ms/op")
    return result


if __name__ == "__main__":
    server.REMOTE = False
    os.environ["DEMO_ACTIVITY"] = "0"
    server.initialize(":memory:")
    awb = server.SEED[-1]["awb"]
    print(f"{len(server.cases)} fresh mock shipments, median of 7 batches")
    data = measure("Unfiltered page", lambda: server.overview({}))
    measure("Search last AWB", lambda: server.overview({"q": [awb]}))
    measure("Lookup last AWB", lambda: server.lookup(awb, "local"))
    measure("Page with JSON encoding", lambda: json.dumps(server.overview({})))
    print("Page bytes", len(json.dumps(data).encode()))
    server.db.close()
