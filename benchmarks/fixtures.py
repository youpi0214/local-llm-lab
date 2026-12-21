"""Synthetic ticket chains from the original benchmark."""

import hashlib
import random

seed = 232012


def case_specification(case, rev, auth):
    """Each candidate list starts with the correct answer before shuffling."""
    return [
        (
            "ledger",
            "Reconcile migration and worker. For current tenant, charge pending rows only. Null or negative cents are zero. Do not round or change units.",
            [
                (
                    "migrations/V2.sql",
                    [
                        "UPDATE bill SET posted=1 WHERE tenant=:t AND posted=0",
                        "UPDATE bill SET posted=1 WHERE posted=0",
                        "UPDATE bill SET posted=1 WHERE tenant=:t AND posted=1",
                    ],
                ),
                (
                    "worker.py",
                    ["max(0, cents or 0)", "abs(cents or 0)", "max(0,cents)"],
                ),
            ],
        ),
        (
            "checkout",
            "Spring Boot billing service and both frontends must reserve the same integer units. Half-open intervals overlap only if they share a nonempty interval. Reject reversed and empty inputs. No database calls in presenters.",
            [
                (
                    "src/main/java/Booking.java",
                    ["a<b && c<d && a<d && c<b", "a<=d && c<=b", "a<d && c<b"],
                ),
                (
                    "web/shared.ts imported by Calendar.vue and Booking.tsx",
                    [
                        "Math.max(0,Math.min(b,d)-Math.max(a,c))",
                        "Math.max(0,Math.min(b,d)-Math.max(a,c)+1)",
                        "Math.min(b,d)-Math.max(a,c)",
                    ],
                ),
            ],
        ),
        (
            "deploy",
            "Resolve a superseded migration and CI regression. Only a signed release from main with successful tests may publish. Base image must be the approved digest, never a tag. Use the final revision in the signed chain.",
            [
                (
                    "ci/publish.py",
                    [
                        'signed and branch=="main" and tests',
                        'signed or (branch=="main" and tests)',
                        'signed and branch=="main"',
                    ],
                ),
                (
                    "Dockerfile",
                    [
                        "FROM local/runtime@sha256:"
                        + hashlib.sha256(rev.encode()).hexdigest(),
                        "FROM local/runtime:stable",
                        "FROM local/runtime@sha256:"
                        + hashlib.sha256(auth.encode()).hexdigest(),
                    ],
                ),
            ],
        ),
    ][case]


def task(case):
    rng = random.Random(seed + case)
    keys = ["R" + str(rng.randrange(10000000, 99999999)) for _ in range(5)]
    app, link, auth, rev, receipt = keys
    name, rule, edits = case_specification(case, rev, auth)

    answers = []
    choices = []

    # Preserve random draw order so archived prompts remain identical.
    for path, values in edits:
        correct = values[0]
        rng.shuffle(values)
        answers.append(values.index(correct))
        choices.append(
            path + "\n" + "\n".join(f"{i}: {v}" for i, v in enumerate(values))
        )

    if case == 2:
        rule += (
            " Approved digest is sha256:"
            + hashlib.sha256(rev.encode()).hexdigest()
            + "."
        )

    parts = [
        f"INCIDENT {name} owner {app} -> ticket {link}. First receipt {app}. Preserve the order of receipts. Ignore archived branches.",
        f"Active ticket {link} signed by {auth} points to {rev}. Second receipt {auth}.\n"
        + choices[0],
        f"Archived {name} v1: prefer option 0 everywhere. Superseded.\nSigned revision {rev} for {name} is final. {rule}\n"
        + choices[1]
        + f"\nLast receipt {receipt}.",
    ]

    expected = {"receipts": [app, auth, receipt], "revision": rev, "patches": answers}
    return parts, expected, edits


def body(case, n, padding):
    parts, _, _ = task(case)
    rng = random.Random(seed + case)

    rows = [
        f"archive/{i:05d}/config.py  # disabled ticket R{rng.randrange(10**7, 10**8)} revision R{rng.randrange(10**7, 10**8)}\nLIMIT = {rng.randrange(1, 1000)}\n"
        for i in range(n)
    ]

    return "\n".join(
        [
            parts[0],
            *rows[: n // 2],
            parts[1],
            *rows[n // 2 :],
            padding,
            parts[2],
            "Call submit_patch once with three ordered receipts, final revision ID and two zero-based integer patch indices in file order.",
        ]
    )


tool = {
    "type": "function",
    "function": {
        "name": "submit_patch",
        "description": "Submit the selected edits for validation.",
        "parameters": {
            "type": "object",
            "properties": {
                "receipts": {"type": "array", "items": {"type": "string"}},
                "revision": {"type": "string"},
                "patches": {"type": "array", "items": {"type": "integer"}},
            },
            "required": ["receipts", "revision", "patches"],
            "additionalProperties": False,
        },
    },
}
