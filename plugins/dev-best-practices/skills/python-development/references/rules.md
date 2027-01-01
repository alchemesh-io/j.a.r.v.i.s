# python-development — detailed examples

## PY-1 Pydantic

```python
# BAD
class Order:
    def __init__(self, vx, vy, label="stop"):
        self.vx, self.vy, self.label = vx, vy, label


# GOOD
class Order(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    vx: float = Field(ge=-1, le=1)
    vy: float = Field(ge=-1, le=1)
    label: Literal["stop", "go"] = "stop"


faster = order.model_copy(update={"vx": 0.5})
```

Allowed plain classes: resource owners (socket/servo/thread wrappers), `Protocol`s, exceptions.
Detect violations: `class X:` with `__init__` assigning fields; `@dataclass`; `NamedTuple`; `TypedDict`; functions returning `dict[str, Any]` as structured data.

## PY-2 Methods vs functions

Detect violations:
- method bodies > ~10 lines or with branching/loops over computed data;
- methods that use `self` only for 0–1 trivial reads (should be function);
- `@staticmethod`;
- subclass overriding a method to change an algorithm (replace with injected callable).

Override-by-function pattern:

```python
Scorer = Callable[[Candidate], float]


def default_score(c: Candidate) -> float: ...


class Explorer(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)
    scorer: Scorer = default_score

    def pick(self, candidates: list[Candidate]) -> Candidate:
        return best_candidate(candidates, self.scorer)
```

Resource-owning method stays thin:

```python
class Robot:
    def __init__(self, config: RobotConfig, link: Link) -> None:
        self._config, self._link = config, link

    def step(self, order: Order) -> None:
        self._link.send(encode_order(order, self._config.scale))  # logic in encode_order
```
