# Chapter 4 — Python programming from the beginning

**Learning objectives.** Read and change the connector's Python code with confidence: values and types,
functions, data classes, modules and packages, exceptions, type hints, validation with Pydantic, virtual
environments and dependency locking, and the habits that keep a long-running network service correct.

**Key terms:** interpreter, module, package, virtual environment, function, argument, return value, `None`,
list, dict, set, tuple, f-string, class, data class, exception, type hint, Pydantic model, validator, lock file.

Every example in this chapter is either taken from the repository or was run against it; outputs shown are real.

---

## 4.1 What Python is, in one paragraph

Python is an interpreted language: you write text files ending in `.py`, and the Python interpreter reads and runs
them. There is no separate compile step you have to manage. That makes it quick to change and test, which suits
integration work, and it is why so many network automation tools (and Juju charms) are written in it. The price is
that mistakes a compiler would catch (a misspelt name, a wrong type) only show up when that line runs, so this
project leans on three safety nets: type hints, strict validation of all input, and tests.

The connector runs on Python 3.10 or later (`requires-python` in `pyproject.toml`); the rock uses Python 3.12 from
Ubuntu 24.04.

## 4.2 Running Python and the virtual environment

A **virtual environment** ("venv") is a private folder with its own interpreter link and its own installed
packages, so this project's libraries never clash with the system's or another project's.

```bash
python3 -m venv .venv            # create it once
. .venv/bin/activate              # use it in this shell (prompt shows (.venv))
pip install -r requirements.lock  # exact versions, each checked against a SHA-256 hash
pip install --no-deps -e .        # the connector itself, editable: code changes take effect immediately
smo-observability --version
```

`requirements.lock` pins every library to one version and one file hash (`--require-hashes` in the Dockerfile).
If someone replaced a package on PyPI, the hash would not match and the install would stop. Chapter 21 explains
why that matters for a tool that holds an SMO token.

## 4.3 Values, names and the built-in types

A **name** refers to a value: `severity = "MAJOR"`. The types you meet constantly in this code:

| Type | Example from the code | Used for |
|---|---|---|
| `str` | `"SubNetwork=Lab,ManagedElement=DU-1"` | DNs, ids, URLs, severities |
| `int`, `float` | `poll_interval_s = 60`, `timeout_s = 10.0` | intervals, counters, metric values |
| `bool` | `subscribe = False` | switches |
| `None` | `mns_root = None` | "not set" |
| `list` | `["notifyNewAlarm", "notifyClearedAlarm"]` | ordered items |
| `dict` | `{"alarmId": "7", "perceivedSeverity": "MAJOR"}` | JSON objects, lookups by key |
| `set` | `{"mns_root", "tmf639_base"}` | membership, no duplicates |
| `tuple` | `("CRITICAL", "MAJOR", "MINOR", ...)` | fixed groups that never change |

JSON from an SMO arrives as nested `dict` and `list` values. `body.get("alarmId")` returns `None` when the key is
missing, where `body["alarmId"]` would raise an error. The connector uses `.get` on everything that comes from
outside, because a producer may leave optional attributes out.

**f-strings** build text: `f"{base}/{name}/{ver}"` puts the three values into one string. That line is the core of
`SourceConfig.mns_base`, which builds `{MnSRoot}/FaultSupervisionMnS/v1800` the way TS 32.158 describes it.

## 4.4 Functions

A function takes arguments, does one job and returns a value. Here is a real one from `models/alarm.py`:

```python
def managed_element(dn: str) -> str:
    """The DN up to and including the ManagedElement RDN; the whole DN when it has none."""
    parts = [p.strip() for p in (dn or "").split(",") if p.strip()]
    for i, p in enumerate(parts):
        if p.startswith("ManagedElement="):
            return ",".join(parts[: i + 1])
    return ",".join(parts) or "unknown"
```

Line by line:

- `dn: str` and `-> str` are **type hints**: the function expects a string and returns one. Python does not
  enforce them at run time; editors and checkers use them, and readers rely on them.
- The text in triple quotes is the **docstring**: what the function is for.
- `[p.strip() for p in ... if p.strip()]` is a **list comprehension**: split the DN at commas, trim spaces, drop
  empty pieces. `(dn or "")` turns `None` into an empty string so `.split` never fails.
- `enumerate(parts)` gives the position and the value together; `parts[: i + 1]` is a **slice**: everything up to
  and including position `i`.

Run against real input:

```text
>>> managed_element("SubNetwork=Lab,ManagedElement=DU-1,GNBDUFunction=1,NRCellDU=3")
'SubNetwork=Lab,ManagedElement=DU-1'
>>> managed_element("")
'unknown'
```

Why it exists: alarm counts per NF use this value as the `nf` label. Using the full cell DN instead would create
one time series per cell and per alarm object, which is how Prometheus servers run out of memory (chapter 15,
"cardinality").

## 4.5 Handling time correctly

Telecom data is full of timestamps, and two classic bugs are mixing time zones and comparing a time that has a zone
with one that has none. `parse_time` turns every RFC 3339 / ISO 8601 string into a UTC time with a zone, or `None`:

```text
>>> parse_time("2026-12-15T16:50:54Z")
datetime.datetime(2026, 12, 15, 16, 50, 54, tzinfo=datetime.timezone.utc)
>>> parse_time("yesterday")
None
```

Rule used throughout the code: inside the program every time is UTC and has a zone; conversion to local time
happens only in Grafana, for display.

## 4.6 Classes and data classes

A **class** describes a kind of object: what data it holds and what it can do. Python's `@dataclass` writes the
boring parts (constructor, comparison, printing) for you. The connector's internal alarm is one:

```python
@dataclass
class Alarm:
    source: str
    alarm_id: str
    object_instance: str
    severity: str
    ...
```

Field names follow the 3GPP AlarmRecord (TS 28.532), so mapping from the Fault Supervision MnS is one-to-one. The
TMF642 adapter maps its own fields into the same class (`adapters/tmforum/tmf642.py`, `to_alarm`), and from then on
nothing downstream knows or cares which standard an alarm came from. That is the "normalized model" of chapter 7.

A class can also hold behaviour. `AlarmStore` (`reconciliation/alarm_store.py`) keeps the active alarms of one
source and decides what each notification means. Here it is used directly, exactly as the runtime uses it:

```python
store = AlarmStore("lab", on_event)
store.reconcile([Alarm("lab", "7", "SubNetwork=1,ManagedElement=DU-1", "MAJOR", raised=t, changed=t)])
store.notify("notifyChangedAlarm", {"alarmId": "7", "eventTime": t5, "perceivedSeverity": "CRITICAL"})
store.notify("notifyChangedAlarm", {"alarmId": "7", "eventTime": t5, "perceivedSeverity": "CRITICAL"})
store.notify("notifyClearedAlarm", {"alarmId": "7", "eventTime": t9})
```

Real output:

```text
accepted
duplicate
accepted
events: [('new', '7', 'MAJOR', 'initial_sync'), ('changed', '7', 'CRITICAL', 'notification'),
         ('cleared', '7', 'CLEARED', 'notification')]
stats:  {'duplicate': 1, 'late': 0, 'out_of_order': 0, 'accepted': 2, 'invalid': 0}
```

The same notification delivered twice is recognised and counted, not applied twice. Chapter 7 explains the other
results (`late`, `out_of_order`); they were all found in live tests against MiniSMO.

`on_event` above is a **callback**: a function handed to another object, which calls it when something happens.
The runtime passes a function that updates metrics and writes a structured event for Loki.

## 4.7 Modules and packages

A **module** is one `.py` file; a **package** is a folder of modules with an `__init__.py`. The connector is the
package `smo_observability` under `src/`:

```text
src/smo_observability/
  configuration/settings.py     configuration model and loading
  security/http.py              the only HTTP client; refuses writes
  adapters/threegpp/fault.py    3GPP Fault Supervision MnS
  adapters/tmforum/tmf642.py    TM Forum TMF642
  reconciliation/alarm_store.py alarm state
  metrics/exporter.py           Prometheus metrics
  runtime.py                    ties it together
  main.py                       command line
```

`from .configuration.settings import load` means "from the module `settings` in the sub-package `configuration`
of this package, take the name `load`". The leading dot is a **relative import**: the same package.

`main.py` ends with `if __name__ == "__main__": sys.exit(cli())`. That block runs only when the file is started as a
program, not when it is imported, so tests can import `cli` without starting anything. `pyproject.toml` maps the
command `smo-observability` to `smo_observability.main:cli` (`[project.scripts]`).

## 4.8 Exceptions: failing loudly and handling failure on purpose

An **exception** is Python's way of saying "this cannot continue". Uncaught, it stops the program and prints a
traceback. The code follows two rules:

1. **Refuse bad input early, with a clear message.** Configuration is validated at start-up; a mistake stops the
   program before it touches the network.
2. **Catch failures of the outside world where they happen, classify them, and carry on.** A producer that is
   down must not stop the connector.

Rule 2 in `discovery/capabilities.py`:

```python
try:
    r = await c.get(url, params=params)
    r.raise_for_status()                  # turns HTTP 4xx/5xx into an exception
    check(r.json())
    out[name] = Capability(name, std, url, "supported", checked=now)
except Exception as e:                    # noqa: BLE001 - classified
    st, d = _classify(e)                  # 401/403 -> unauthorized, 404 -> not_offered, TLS -> tls_error ...
    out[name] = Capability(name, std, url, st, d, now)
```

Catching `Exception` broadly is normally a smell; here it is deliberate, because every failure is turned into a
status that shows up on a dashboard (`smo_interface_up`) and in `juju status`. The comment tells linters and readers
that it was intended.

## 4.9 Validation with Pydantic: never trust input

All configuration goes through Pydantic models in `configuration/settings.py`. A model is a class whose fields have
types and rules; Pydantic checks them when data comes in.

```python
class Strict(BaseModel):
    model_config = {"extra": "forbid"}        # an unknown key is an error, not silently ignored

class SourceConfig(Strict):
    id: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_.-]+$")
    url: Optional[HttpUrl] = None
    ...
    @field_validator("url", "mns_root", "tmf639_base", "tmf642_base")
    @classmethod
    def _https(cls, v):
        if v is not None and v.scheme != "https":
            raise ValueError("management interfaces must use https")
        return v
```

Real behaviour:

```text
url: http://smo.test           -> ValidationError: source.url
                                  Value error, management interfaces must use https
source.colour: red             -> ValidationError: source.colour  Extra inputs are not permitted
url: https://smo.test:8770     -> mns_root = https://smo.test:8770/3GPPManagement, alarm interface 3gpp-fault-mns
```

`extra: forbid` catches typos: `poll_intervall_s: 30` would otherwise be ignored and the default used, and nobody
would notice for weeks. A **validator** is a method Pydantic calls for you; `@classmethod` means it receives the
class rather than an instance. A **model validator** (`mode="after"`) checks combinations of fields, for example
that `client_cert_file` and `client_key_file` are set together, and fills in the standard interface locations from
`url`.

## 4.10 Type hints you will see

| Hint | Meaning |
|---|---|
| `Optional[str]` | a string or `None` |
| `list[str]`, `dict[str, int]` | list of strings; dict from string to int |
| `Literal["auto", "3gpp-fault-mns", "tmf642-alarm-management"]` | exactly one of these strings |
| `Callable[[str, Alarm, str], None]` | a function taking those arguments and returning nothing |
| `async def f() -> dict` | a coroutine that eventually returns a dict (chapter 5) |

`from __future__ import annotations` at the top of each module lets hints refer to classes defined later in the
same file.

## 4.11 Reading a file safely

Secrets are read from files, never from configuration:

```python
def token(self) -> Optional[str]:
    if self.token_file:
        return self.token_file.read_text(encoding="utf-8").strip() or None
```

`.strip()` removes the trailing newline most editors add (a classic cause of "401 Unauthorized" with a token that
looks right). `or None` turns an empty file into "no token". The file is read on every token use, so rotating the
Juju secret takes effect without a code change; the charm restarts the service anyway.

## 4.12 Style rules in this repository

- One job per function; a docstring when the "why" is not obvious from the code.
- Everything from outside (JSON, configuration, files) is checked; inside the program, trust the types.
- No secrets in logs: every log line passes `security/redact.py`.
- No bare `print` in library code; the command line prints JSON, the service writes structured events.
- Tests next to every change (chapter 22). `python -m pytest -q tests` must pass before a commit.

## 4.13 Exercises

1. In a Python shell inside the venv, import `managed_element` and try a DN with spaces after the commas and a DN
   with no `ManagedElement`. Explain the outputs.
2. Write a configuration file with `source.url` set and a misspelt key. Run `smo-observability validate --config
   <file>` and read the error.
3. Add a `print(store.stats)` after each call in 4.6 and deliver the clear twice. Which counter changes?
4. Change `poll_interval_s` to 5 in a test configuration. Which rule refuses it, and where is that rule written?

## 4.14 Summary

Python code in this project is ordinary, explicit Python: small functions, data classes for the normalized model,
Pydantic models for everything that comes from outside, exceptions turned into visible statuses, and a locked,
hashed set of dependencies. The next chapter adds the one less ordinary part: doing many network calls at once
without letting any one of them freeze the program.
