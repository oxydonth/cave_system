# cave_system — architecture review

| | |
|---|---|
| Work package | 52 ([work-packages.md](../work-packages.md#wp52--architecture-review)) |
| Commit read | `9184ff86881efede60aa4b4e95204ec76ff7b711`, the `main` of 13 December 2026 |
| State | In progress: the skeleton. Areas marked "pending" are not read yet |

This is a review of the whole system as it is built, at one commit. It changes nothing the system runs. It says
where the architecture holds, where the code has moved away from the [concept](../concept.md), and what should
change before more is built on it. Every finding has evidence that a second reader can reproduce at the commit
above: a file and line, or a command and its output.

## How to read it

**Severities.** Three, by what a finding costs if nothing is done:

| Severity | Meaning |
|---|---|
| high | A wrong result can reach a room's heating, the door, the cooling, the state or the server's ability to update and restore; or a contract is stated differently by the concept and the code in a way that a part relying on it gets wrong. To be decided before more is built on the part |
| medium | No wrong result today, but a cost that grows with every package built on the part, or a rule kept in several places that has already drifted. To be planned |
| low | Small and local. To be fixed when the part is next touched, or left |

**Sizes.** "A fix" is one small pull request. "A work package" needs a plan of its own.

**Identifiers.** `F<area>.<number>`: `F3.2` is the second finding of area 3.

**Weaknesses that still work.** A finding that someone could use against a running server, the repository, the
owner's account, the home or the people in it is not in this document (the rule of work packages 52 to 54). The
summary gives their number and area only.

## Summary

Pending.

## The system as built

Pending: the components, who calls whom, what is stored where, what crosses which boundary, compared with
concept section 4.

## The areas

### 1. The integrations' structure

Pending.

### 2. The contracts

Pending.

### 3. State

Pending.

### 4. Time

Pending.

### 5. Failure

Pending.

### 6. Operations

Pending.

### 7. Configuration

Pending.

### 8. The dashboard generator and the notification package

Pending.

### 9. Tests and pipeline

Pending.

### 10. Dependencies

Pending.

### 11. Documents

Pending.

### 12. Trust boundaries and data flows

Pending.

## What proved right and should stay

Pending.

## The findings in one table

Pending.
