"""Public coding exercises and independent examples for isolated evaluation."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Exercise:
    """A prompt, isolated runner and known-good control for the same scoring path."""

    request: str
    command: tuple[str, ...]
    filename: str
    harness: str
    reference: str
    expected: str


PYTHON = ("/usr/bin/python3", "-I", "-B", "/case/check.py")
CASES = {
    "python": Exercise(
        "Implement Python def pages(total, size) returning the minimum number of pages "
        "for nonnegative item counts and positive page sizes. Support arbitrary integers.",
        PYTHON,
        "check.py",
        """@
for n, size in [(0, 5), (4, 5), (5, 5), (11, 5), (10**20 + 1, 10)]:
    print(pages(n, size))""",
        "def pages(total, size): return (total + size - 1) // size",
        "0 1 1 3 10000000000000000001",
    ),
    "typescript": Exercise(
        "Implement TypeScript function unique(xs: number[]): number[] returning distinct "
        "numbers in first-seen order without mutating xs. No exports.",
        ("/usr/bin/node", "--max-old-space-size=128", "/case/check.ts"),
        "check.ts",
        """@
for (const input of [[], [3, 0, 3, -1, 0], [1, 1]]) {
  console.log(JSON.stringify([unique(input), input]))
}""",
        "function unique(xs: number[]): number[] { return [...new Set(xs)] }",
        "[[],[]] [[3,0,-1],[3,0,3,-1,0]] [[1],[1,1]]",
    ),
    "java": Exercise(
        "Return only a Java 21 static method static long midpoint(long a, long b) "
        "computing floor((a+b)/2) without overflow, even at signed extremes. No class.",
        ("/usr/bin/java", "-Xmx128m", "/case/Check.java"),
        "Check.java",
        """class Check {
@
public static void main(String[] args) {
  long m = Long.MAX_VALUE;
  for (long[] pair : new long[][]{{1,4},{-4,1},{m,m},{Long.MIN_VALUE,m}})
    System.out.println(midpoint(pair[0],pair[1]));
}
}""",
        "static long midpoint(long a,long b){return (a & b) + ((a ^ b) >> 1);}",
        "2 -2 9223372036854775807 -1",
    ),
    "spring": Exercise(
        "Return exactly three Spring Boot application.properties settings. Use port 8081, "
        "turn off JPA open-in-view, and expose only health and info via Actuator web.",
        PYTHON,
        "check.py",
        """rows = [line.split("=",1) for line in open("/case/answer") if line.strip()]
settings = {k.strip():v.strip() for k,v in rows}
print(len(rows),settings["server.port"],settings["spring.jpa.open-in-view"])
print(*sorted(x.strip() for x in settings["management.endpoints.web.exposure.include"].split(",")))""",
        "server.port=8081\nspring.jpa.open-in-view=false\nmanagement.endpoints.web.exposure.include=health,info",
        "3 8081 false health info",
    ),
    "sql": Exercise(
        "Write one SELECT using SQL common to PostgreSQL and SQLite. Given customers(id) "
        "and orders(customer_id, amount, paid boolean), return each customer's id and sum "
        "of paid amounts, including zero for customers with none. Order by customer id.",
        PYTHON,
        "check.py",
        """import sqlite3
db=sqlite3.connect(":memory:")
db.executescript("""
        + repr(
            "CREATE TABLE customers(id integer); CREATE TABLE orders(customer_id int,amount int,paid boolean); "
            "INSERT INTO customers VALUES (1),(2),(3); INSERT INTO orders VALUES "
            "(1,4,true),(1,4,true),(1,8,false),(2,10,false);"
        )
        + """)
db.execute("PRAGMA query_only=ON")
for row in db.execute(open("/case/answer").read()):
    print(*row)""",
        "SELECT id,COALESCE(SUM(amount),0) FROM customers LEFT JOIN orders ON customer_id=id AND paid GROUP BY id ORDER BY id",
        "1 8 2 0 3 0",
    ),
    "concurrency": Exercise(
        "Fix a complex asyncio single-flight bug in Python 3.12. Two fixes failed: "
        "awaiting the shared task directly propagates waiter cancellation, and a "
        "per-waiter finally block evicts work still in flight. Obtain one focused "
        "implementation consultation if enabled. Implement class Flight with "
        "async get(self, key, factory), where factory() returns a coroutine. "
        "Share overlapping calls per key, isolate cancelled waiters, keep different "
        "keys independent, and evict completed and failed tasks for immediate retry. "
        "The technical constraints for any handoff are: Python 3.12, asyncio, "
        "single event loop, synchronous factory returning a coroutine. Preserve all "
        "processing restrictions. Include imports and the complete class.",
        PYTHON,
        "check.py",
        """@
import asyncio

async def check():
    cache = Flight()
    calls = []
    gate = asyncio.Event()

    async def load():
        calls.append(1)
        await gate.wait()
        return 17

    async def fail():
        raise ValueError("retry")

    first = asyncio.create_task(cache.get("a", load))
    second = asyncio.create_task(cache.get("a", load))
    await asyncio.sleep(0)
    await asyncio.sleep(0)
    first.cancel()

    try:
        await first
    except asyncio.CancelledError:
        print("cancelled")

    try:
        await cache.get("b", fail)
    except ValueError:
        print("failed")

    third = asyncio.create_task(cache.get("a", load))
    await asyncio.sleep(0)
    await asyncio.sleep(0)
    gate.set()
    print(await second, await third, len(calls))
    print(await cache.get("b", load), await cache.get("a", load), len(calls))

asyncio.run(asyncio.wait_for(check(), 3))""",
        """import asyncio

class Flight:
    def __init__(self):
        self.tasks = {}

    async def get(self, key, factory):
        task = self.tasks.get(key)

        if task is None or task.done():
            task = asyncio.create_task(factory())
            self.tasks[key] = task
            task.add_done_callback(lambda done: self.remove(key, done))

        return await asyncio.shield(task)

    def remove(self, key, done):
        if self.tasks.get(key) is done:
            del self.tasks[key]""",
        "cancelled failed 17 17 1 17 17 3",
    ),
    "integrity": Exercise(
        "Design a data integrity guard for a cross-module inventory migration. "
        "Implement a pure Python function reserve(stock: int, seen: set[str], "
        "key: str, qty: int) -> tuple[int, set[str]]. Stock is a single integer "
        "for one product. Each key identifies a request. For example, reserve(5, "
        "set(), 'x', 2) returns (3, {'x'}). Return "
        "(stock, seen) with updated integer stock and set of accepted keys. "
        "Reject duplicate keys, nonpositive quantities or insufficient inventory "
        "without changes. Never mutate the input. The technical constraints for any "
        "handoff are Python 3.12, scalar stock, request identifiers and immutable input "
        "semantics. Preserve all processing restrictions. Return only this function.",
        PYTHON,
        "check.py",
        """@
stock, seen = 5, set()
for key, qty in [('a',3),('a',3),('b',3),('c',0),('d',-1),('b',2)]:
    prior = set(seen)
    old = seen
    stock, seen = reserve(stock,seen,key,qty)
    print(stock, ''.join(sorted(seen)), old == prior)""",
        "def reserve(stock,seen,key,qty):\n    if key in seen or not 0 < qty <= stock: return stock,seen\n    return stock-qty,seen|{key}",
        "2 a True 2 a True 2 a True 2 a True 2 a True 0 ab True",
    ),
}
