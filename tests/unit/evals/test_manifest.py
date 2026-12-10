"""A run's manifest (the lead's audit of 2 Dec, section 1): every part that decides what a run
measures is recorded, and a change in any one of them is found and named. Invented text only."""

from __future__ import annotations

import dataclasses
import json
from pathlib import Path
from typing import Any

import pytest

from vedic.evals import manifest as manifests
from vedic.evals.manifest import Manifest, differences


def made(**changes: Any) -> Manifest:
    fields: dict[str, Any] = {
        "made": "2026-12-02T12:00:00+00:00",
        "git": "abc123",
        "code": "code-1",
        "packages_lock": "lock-1",
        "config": {"pipeline.yaml": "c1", "models.yaml": "m1", "app.yaml": "a1"},
        "prompts": {"write_normal/v2": "p1", "support_check/v1": "s1"},
        "models": {"write_normal": {"model": "invented-model-a", "max_tokens": 1200}},
        "embedding": {"model": "invented-embedding", "full_dim": 3072},
        "question_set": {"name": "smoke", "part": "all", "n": 3, "sha": "q1"},
        "scope": "mini",
        "corpus": "mini library: 12 passages, fingerprint aaaa",
        "keyword": {"kw_latn": {"build": "20261201T000000-ffff", "fingerprint": "ffff"}},
        "dense": {"passages_mini": {"collection": "passages_mini__1", "points": 12, "dim": 1536}},
        "arms_enabled": ["exact_mantra", "kw_passage", "dense_passage"],
        "arms_wired": ["exact_mantra", "kw_passage", "dense_passage"],
        "settings": {"support_check": True, "selector_doubt": "decline"},
        "approved": {"store": "none"},
    }
    fields.update(changes)
    return Manifest(**fields)


def test_two_runs_on_the_same_thing_have_no_difference_and_one_identity() -> None:
    first = made()
    later = made(made="2026-12-03T09:00:00+00:00", git="def456", dirty=["src/vedic/x.py"])
    # The time, the commit and its unsaved files say when and where. A notes-only commit
    # changes the commit and nothing a run measures; `code` covers what the commit names.
    assert differences(first, later) == []
    assert first.identity() == later.identity()


@pytest.mark.parametrize(
    ("changed", "names"),
    [
        ({"prompts": {"write_normal/v2": "EDITED", "support_check/v1": "s1"}}, "write_normal/v2"),
        ({"settings": {"support_check": False, "selector_doubt": "decline"}}, "support_check"),
        ({"corpus": "mini library: 13 passages, fingerprint bbbb"}, "corpus"),
        ({"keyword": {"kw_latn": {"build": "20261202T000000-eeee"}}}, "kw_latn"),
        (
            {"dense": {"passages_mini": {"collection": "passages_mini__2", "points": 12}}},
            "passages_mini",
        ),
        ({"models": {"write_normal": {"model": "invented-model-b"}}}, "write_normal"),
        ({"config": {"pipeline.yaml": "c2", "models.yaml": "m1", "app.yaml": "a1"}}, "pipeline"),
        ({"code": "code-2"}, "code"),
        ({"packages_lock": "lock-2"}, "packages_lock"),
        ({"arms_wired": ["exact_mantra", "kw_passage"]}, "arms_wired"),
        ({"approved": {"store": "DbApprovedStore", "answers": 4}}, "approved"),
        ({"mode": "approved_only"}, "mode"),
        ({"question_set": {"name": "smoke", "part": "all", "n": 3, "sha": "q2"}}, "sha"),
    ],
)
def test_a_change_in_any_one_part_is_found_and_named(changed: dict[str, Any], names: str) -> None:
    before, after = made(), made(**changed)
    lines = differences(before, after)
    assert len(lines) == 1, lines
    assert lines[0].startswith(f"{next(iter(changed))}:") and names in lines[0]
    assert before.identity() != after.identity()


def test_a_prompt_file_added_between_two_runs_is_no_difference_by_itself() -> None:
    # A new version's file changes nothing a stage reads: the version in use is named in the
    # code or in the settings, and those are compared.
    before = made()
    after = made(prompts={**before.prompts, "understand/v7": "new"})
    assert differences(before, after) == []


def test_an_index_that_could_not_be_read_never_equals_one_that_could() -> None:
    known = made()
    unknown = made(dense={"unreachable": {"error": "ConnectError"}}, corpus="unknown (Error)")
    assert [line.split(":")[0] for line in differences(known, unknown)] == ["corpus", "dense"]


def test_the_code_hash_changes_with_any_file_and_reads_the_folder_as_it_is(
    tmp_path: Path,
) -> None:
    (tmp_path / "a").mkdir()
    (tmp_path / "a" / "one.py").write_text("x = 1\n", encoding="utf-8")
    (tmp_path / "two.py").write_text("y = 2\n", encoding="utf-8")
    first = manifests.code_hash(tmp_path)
    assert manifests.code_hash(tmp_path) == first
    (tmp_path / "a" / "one.py").write_text("x = 3\n", encoding="utf-8")
    edited = manifests.code_hash(tmp_path)
    assert edited != first
    (tmp_path / "a" / "one.py").write_bytes(b"x = 3\r\n")  # the same file with Windows endings
    assert manifests.code_hash(tmp_path) == edited
    (tmp_path / "three.py").write_text("", encoding="utf-8")
    assert manifests.code_hash(tmp_path) != edited


def test_every_settings_file_and_every_prompt_has_its_own_hash(tmp_path: Path) -> None:
    (tmp_path / "pipeline.yaml").write_text("a: 1\n", encoding="utf-8")
    (tmp_path / "app.yaml").write_text("b: 2\n", encoding="utf-8")
    hashes = manifests.config_hashes(tmp_path)
    assert sorted(hashes) == ["app.yaml", "pipeline.yaml"]
    (tmp_path / "app.yaml").write_text("b: 3\n", encoding="utf-8")
    assert manifests.config_hashes(tmp_path)["app.yaml"] != hashes["app.yaml"]
    assert manifests.config_hashes(tmp_path)["pipeline.yaml"] == hashes["pipeline.yaml"]

    prompts = tmp_path / "prompts"
    (prompts / "write_normal").mkdir(parents=True)
    (prompts / "write_normal" / "v1.md").write_text("An invented prompt.\n", encoding="utf-8")
    (prompts / "write_normal" / "v2.md").write_text("Another invented prompt.\n", encoding="utf-8")
    (prompts / "write_normal" / "schema.json").write_text("{}", encoding="utf-8")
    found = manifests.prompt_hashes(prompts)
    assert sorted(found) == ["write_normal/v1", "write_normal/v2"]
    (prompts / "write_normal" / "v2.md").write_text("An edited prompt.\n", encoding="utf-8")
    again = manifests.prompt_hashes(prompts)
    assert again["write_normal/v1"] == found["write_normal/v1"]
    assert again["write_normal/v2"] != found["write_normal/v2"]


def test_the_roles_carry_their_model_and_a_run_s_own_output_limit() -> None:
    from vedic.llm import config as llm_config

    roles, embedding = manifests.roles()
    assert {"model", "effort", "no_thinking", "max_tokens", "batch"} == set(roles["write_normal"])
    assert embedding["model"] and embedding["full_dim"]
    kept = roles["write_normal"]["max_tokens"]
    with llm_config.run_limits({"write_normal": 1777}):
        limited, _ = manifests.roles()
    assert limited["write_normal"]["max_tokens"] == 1777 != kept


@dataclasses.dataclass(frozen=True)
class Question:
    qid: str
    question: str


def test_the_question_set_is_named_by_a_hash_that_holds_no_question() -> None:
    questions = [Question("q1", "An invented question?"), Question("q2", "Another one?")]
    first = manifests.set_identity("smoke", "all", questions)
    assert first["n"] == 2 and "invented" not in json.dumps(first)
    reworded = [questions[0], Question("q2", "Another one, reworded?")]
    assert manifests.set_identity("smoke", "all", reworded)["sha"] != first["sha"]
    reordered = manifests.set_identity("smoke", "all", questions[::-1])
    assert reordered["sha"] != first["sha"]
    assert manifests.set_identity("smoke", "all", questions[:1])["n"] == 1


def test_the_keyword_builds_in_use_are_read_from_session_b_s_own_layout(tmp_path: Path) -> None:
    """Built with session B's `build_indexes`, so a change to its layout fails here instead of
    leaving every manifest without its keyword identity."""
    from vedic.search.keyword import PassageRow, build_indexes

    rows = [
        PassageRow("p1", "rig/90/1/1", "en", "An invented passage about a lamp."),
        PassageRow("p2", "rig/90/1/2", "en", "Another invented passage about a river."),
    ]
    built = build_indexes(rows, tmp_path)
    found = manifests.keyword_identity(tmp_path)
    assert set(found) == {"kw_latn"} and found["kw_latn"]["build"] == built["latn"]
    assert found["kw_latn"]["documents"] == 2
    assert found["kw_latn"]["fingerprint"] and found["kw_latn"]["tokenizer"]

    cards = tmp_path / "cards"
    build_indexes([PassageRow("p3", "rig/90/1/3", "en", "An invented card.")], cards)
    assert set(manifests.keyword_identity(tmp_path)) == {"kw_latn", "cards/kw_latn"}

    rebuilt = build_indexes([*rows, PassageRow("p4", "rig/90/1/4", "en", "A new one.")], tmp_path)
    assert manifests.keyword_identity(tmp_path)["kw_latn"]["build"] == rebuilt["latn"]
    assert manifests.keyword_identity(tmp_path)["kw_latn"]["documents"] == 3
    assert manifests.keyword_identity(tmp_path / "nothing-here") == {}


@dataclasses.dataclass
class Alias:
    alias_name: str
    collection_name: str


class FakeQdrant:
    """As much of Qdrant's client as the manifest asks: the aliases and each collection."""

    def __init__(self, aliases: dict[str, str], plain: tuple[str, ...] = ()) -> None:
        self.aliases = aliases
        self.plain = plain

    async def get_aliases(self) -> Any:
        found = [Alias(alias, name) for alias, name in self.aliases.items()]
        return type("Aliases", (), {"aliases": found})()

    async def collection_exists(self, name: str) -> bool:
        return name in self.plain

    async def get_collection(self, name: str) -> Any:
        vectors = type("Vectors", (), {"size": 1536})()
        params = type("Params", (), {"vectors": vectors})()
        config = type("Config", (), {"params": params})()
        return type("Info", (), {"points_count": 12, "config": config})()


async def test_the_collection_behind_an_alias_is_what_names_the_vectors() -> None:
    aliases = ["passages_mini", "translations_mini", "questions_mini"]
    before = await manifests.dense_identity(aliases, FakeQdrant({"passages_mini": "build-1"}))
    assert before == {"passages_mini": {"collection": "build-1", "points": 12, "dim": 1536}}
    # The alias moves to another build: no file changes, and the manifest still sees it.
    after = await manifests.dense_identity(aliases, FakeQdrant({"passages_mini": "build-2"}))
    assert differences(made(dense=before), made(dense=after)) == ["dense: passages_mini"]
    plain = await manifests.dense_identity(aliases, FakeQdrant({}, plain=("questions_mini",)))
    assert plain["questions_mini"]["collection"] == "questions_mini"


async def test_a_qdrant_that_cannot_be_reached_is_recorded_and_never_raised() -> None:
    class Down:
        async def get_aliases(self) -> Any:
            raise ConnectionError("an invented failure that must not be quoted")

    found = await manifests.dense_identity(["passages_mini"], Down())
    assert found == {"unreachable": {"error": "ConnectionError"}}


def test_the_wired_settings_are_read_from_the_services_themselves() -> None:
    from vedic.answer.collect import DeepSettings
    from vedic.answer.pipeline import Services
    from vedic.search.select import HaikuSelector

    @dataclasses.dataclass(frozen=True)
    class Pool:
        max_passages: int = 80
        add_twins: bool = False

    class Retriever:
        settings = Pool()

        async def retrieve(self, understanding: Any) -> list[Any]:
            return []

    services = Services(
        retriever=Retriever(),
        selector=HaikuSelector(2),
        works=lambda ids: {},
        deep=DeepSettings(max_mantras=7),
        support_check=False,
        selector_doubt="write",
    )
    settings = manifests.wired_settings(services)
    assert settings["support_check"] is False and settings["selector_doubt"] == "write"
    assert settings["attribution"] == "mend" and settings["gap_rule"] == "any"  # D-84
    assert settings["select_prompt"] == ["select", 2]
    assert settings["understand_prompt"][0] == "understand"
    assert settings["deep"]["max_mantras"] == 7
    assert settings["family"] == {"scope": "record", "max_chars": settings["family"]["max_chars"]}
    assert settings["pool"] == {"max_passages": 80, "add_twins": False}
    assert settings["library"] is False
    json.dumps(settings)  # every value is plain: it goes into run.json
    other = manifests.wired_settings(dataclasses.replace(services, support_check=True))
    assert differences(made(settings=settings), made(settings=other)) == ["settings: support_check"]
    assert "topics" not in settings  # no topics, as the API has it

    def shortlist(understanding: Any) -> list[Any]:
        return []

    shortlist.topic_list = "v1"  # type: ignore[attr-defined]  # as the wiring marks it (#361)
    listed = manifests.wired_settings(dataclasses.replace(services, topics=shortlist))
    assert listed["topics"] == "whole_list v1"
    assert differences(made(settings=settings), made(settings=listed)) == ["settings: topics"]

    # #382's route guard: absent while C's no_quotes is wired (the Services default; the
    # service's build_services sets a finder since D-76); recorded when a finder is set, so a
    # run before D-76 and one after differ in that one setting.
    assert "find_quoted" not in settings

    def finder(question: str) -> str | None:
        return None

    guarded = manifests.wired_settings(dataclasses.replace(services, find_quoted=finder))
    assert guarded["find_quoted"] is True
    assert differences(made(settings=settings), made(settings=guarded)) == ["settings: find_quoted"]

    # D-77: the writer's own quotation marks taken off an unfound segment. Absent under the
    # Services default (off); recorded when a service has it on, as build_services does.
    assert "unquote_unfound" not in settings
    unquoted = manifests.wired_settings(dataclasses.replace(services, unquote_unfound=True))
    assert unquoted["unquote_unfound"] is True
    assert differences(made(settings=settings), made(settings=unquoted)) == [
        "settings: unquote_unfound"
    ]


def test_the_approved_store_says_what_it_holds_when_it_can() -> None:
    assert manifests.approved_identity(None) == {"store": "none"}

    class Plain:
        pass

    class Telling:
        def identity(self) -> dict[str, Any]:
            return {"answers": 2, "sha": "abcd"}

    class Broken:
        def identity(self) -> dict[str, Any]:
            raise RuntimeError("an invented failure that must not be quoted")

    assert manifests.approved_identity(Plain()) == {"store": "Plain"}
    assert manifests.approved_identity(Telling()) == {
        "store": "Telling",
        "answers": 2,
        "sha": "abcd",
    }
    assert manifests.approved_identity(Broken()) == {"store": "Broken", "error": "RuntimeError"}


async def test_an_invented_run_records_no_library_no_index_and_no_service() -> None:
    built = await manifests.build(
        question_set={"name": "smoke", "part": "all", "n": 3, "sha": "q1"},
        scope="mini",
        invented=True,
        llm_mode="replay",
    )
    assert (built.scope, built.corpus, built.keyword, built.dense) == ("none", None, {}, {})
    assert built.settings == {} and built.approved == {"store": "none"}
    assert built.code and built.packages_lock and built.config and built.prompts and built.models
    assert "anthropic" in built.packages
    json.loads(built.model_dump_json())  # numbers, names and hashes only
