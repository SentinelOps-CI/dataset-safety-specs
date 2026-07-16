# Python type definitions for dataset safety guards

from typing import List, Optional, Tuple
from dataclasses import dataclass, field


@dataclass
class Row:
    """Row representation with tagged fields for safety checking."""

    phi: List[str] = field(default_factory=list)
    age: Optional[int] = None
    gdpr_special: List[str] = field(default_factory=list)
    custom_fields: List[Tuple[str, str]] = field(default_factory=list)

    def __post_init__(self):
        if self.age is not None and self.age < 0:
            raise ValueError("Age cannot be negative")
