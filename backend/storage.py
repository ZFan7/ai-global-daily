"""Atomic JSON state and immutable digest snapshots."""

import json
import os
from datetime import date
from pathlib import Path
from tempfile import NamedTemporaryFile

from pydantic import AwareDatetime, Field

from .models import News, Record, SourceStatus


class Usage(Record):
    date: date
    requests: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0


class State(Record):
    updated_at: AwareDatetime | None = None
    collected_at: AwareDatetime | None = None
    articles: list[News] = Field(default_factory=list)
    sources: list[SourceStatus] = Field(default_factory=list)
    usage: dict[str, Usage] = Field(default_factory=dict)
    analysis_cache: dict[str, dict] = Field(default_factory=dict)


def atomic_write(path: Path, text: str) -> None:
    if path.is_file() and path.read_text(encoding='utf-8') == text:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = None
    try:
        with NamedTemporaryFile(mode='w', encoding='utf-8', newline='\n', dir=path.parent,
                                suffix='.tmp', delete=False) as temporary:
            temp_path = Path(temporary.name)
            temporary.write(text)
        os.replace(temp_path, path)
    finally:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)


def write_json(path: Path, value) -> None:
    atomic_write(path, json.dumps(value, ensure_ascii=False, indent=2) + '\n')


def load_state(directory: Path) -> State:
    path = directory / 'state.json'
    return State.model_validate_json(path.read_text(encoding='utf-8')) if path.is_file() else State()


def save_state(directory: Path, state: State) -> None:
    write_json(directory / 'state.json', state.model_dump(mode='json'))
