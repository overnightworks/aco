"""One GitHub item behind the `gh` transport `GitHubForge` takes: the REST read of its body, its
edit history and last transfer as the GraphQL reads answer them, and the PATCH that saves a body
and records it as the newest revision, after the body it replaces on a first edit. A test
arranges the item and reads what was sent."""

import json
from dataclasses import dataclass, field

from aco.protocol import ClaimError

WRITE_TIME = "2026-12-05T12:18:00Z"


@dataclass(frozen=True)
class Revision:
    """One revision of the item's body, as the edit history lists it."""

    text: str | None
    editor: str | None = "ghost"
    edited_at: str = "2026-12-05T09:00:00Z"
    deleted: bool = False

    def node(self) -> dict[str, object]:
        return {
            "diff": self.text,
            "editedAt": self.edited_at,
            "deletedAt": "2026-12-05T09:30:00Z" if self.deleted else None,
            "editor": None if self.editor is None else {"login": self.editor},
        }


def item_body_answer(
    typename: str,
    body: str,
    newest_revisions: list[dict[str, object]],
    transferred_at: str | None = None,
) -> dict[str, object]:
    """GitHub's answer to the read before a body write (`github_graphql.ITEM_BODY_READ`): an
    issue's `body`, newest revision nodes and last transfer, or the bare `__typename` of
    anything else."""
    if typename != "Issue":
        return {"__typename": typename}
    transfers = [] if transferred_at is None else [{"createdAt": transferred_at}]
    return {
        "__typename": typename,
        "body": body,
        "userContentEdits": {"nodes": newest_revisions},
        "timelineItems": {"nodes": transfers},
    }


@dataclass
class ItemOnGitHub:
    """The item's `body` and its `revisions`, newest first. `transferred_at` is its last
    transfer; `typename` is `Issue` or `PullRequest`; `pre_write_body` is the body the GraphQL
    read before the write answers when the item changed after aco read it; `graphql_line_ending`
    is the line ending of that body and of the revision a first edit records (REST answers
    `\n`); `racing` is a revision saved between that read and the PATCH; `pre_write_failure`
    fails that read; `label_failure` fails the label write that follows a body with an
    `attempt` table."""

    body: str
    revisions: list[Revision] = field(default_factory=list[Revision])
    transferred_at: str | None = None
    typename: str = "Issue"
    pre_write_body: str | None = None
    graphql_line_ending: str = "\n"
    racing: Revision | None = None
    pre_write_failure: ClaimError | None = None
    label_failure: ClaimError | None = None
    patches: list[str] = field(default_factory=list[str])

    def run(self, arguments: list[str], *, input_data: bytes | None = None) -> str:
        if "graphql" in arguments:
            query = next(part for part in arguments if part.startswith("query="))
            if "timelineItems" in query:
                return self._answered_before_the_write()
            return json.dumps({"n0": {"userContentEdits": {"nodes": self._newest(2)}}})
        if any(part.endswith("/labels") for part in arguments):
            return self._labelled(json.loads(input_data or b"{}")["labels"])
        if input_data is not None:
            return self._patched(json.loads(input_data)["body"])
        return json.dumps(
            {
                "state": "open",
                "title": "Claims",
                "body": self.body,
                "author_association": "MEMBER",
                "labels": [],
                "parent": None,
                "is_landing": self.typename == "PullRequest",
            }
        )

    def _newest(self, count: int) -> list[dict[str, object]]:
        return [revision.node() for revision in self.revisions[:count]]

    def _answered_before_the_write(self) -> str:
        if self.pre_write_failure is not None:
            raise self.pre_write_failure
        live = self.body if self.pre_write_body is None else self.pre_write_body
        return json.dumps(
            {
                "n0": item_body_answer(
                    self.typename,
                    live.replace("\n", self.graphql_line_ending),
                    self._newest(1),
                    self.transferred_at,
                )
            }
        )

    def _labelled(self, labels: list[str]) -> str:
        if self.label_failure is not None:
            raise self.label_failure
        return json.dumps([{"name": label} for label in labels])

    def _patched(self, body: str) -> str:
        if not self.revisions:
            replaced = self.body.replace("\n", self.graphql_line_ending)
            self.revisions.append(Revision(replaced, editor=None))
        if self.racing is not None:
            self.revisions.insert(0, self.racing)
        self.patches.append(body)
        self.revisions.insert(0, Revision(body, editor="aco", edited_at=WRITE_TIME))
        self.body = body
        return json.dumps({"body": body})
