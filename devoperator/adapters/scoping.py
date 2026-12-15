"""Pure message-scoping rules for the two Chromium-based applications.

The adapters read the accessibility tree into a simple :class:`Node` tree and
then call the functions below.  Keeping the rules pure makes every capture
case testable without a live window.

Version 1.1.1 rules (hover-scoped copy):
1. the newest *assistant* message is identified by its container role marker
   (name / automation id) and a stable container identity (runtime id), never
   by "lowest text on the screen";
2. user messages, tool activity, system notices and the composer are never
   assistant messages;
3. the message-level Copy control must be owned by the hovered message
   container, or be provably geometrically associated with it and no other
   message; code/table/link/prompt/image/math Copy controls are rejected;
4. ambiguity fails closed: two message Copy controls in one message, or two
   controls that could belong to the message, produce no capture source;
5. the message identity comes from the container, so identical text in a new
   turn still has a new identity.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import Iterable, Optional

from ..winput import Rect

# Labels that mean "copy the whole message".
MESSAGE_COPY_HINTS = ("copy message", "copy response", "copy answer",
                      "copy assistant", "copy text", "copy markdown", "copy")

# Labels that must never be used, even though they contain "copy".
UNSAFE_COPY_HINTS = ("copy code", "copy table", "copy link", "copy prompt",
                     "copy image", "copy math", "copy block", "copy cell",
                     "copy to clipboard code", "copy snippet", "copy file")

# Role markers are read from the container's own name and automation id only.
ASSISTANT_ROLE_HINTS = ("assistant", "chatgpt said", "freebuff said",
                        "model response", "response from", "answer from")
USER_ROLE_HINTS = ("you said", "user message", "from you", "human message",
                   "your message", "user prompt")
OTHER_ROLE_HINTS = ("tool", "activity", "thinking", "working", "system",
                    "notification", "typing", "status", "code block", "snippet",
                    "composer", "editor", "sidebar", "toolbar")

# Only container-like controls can be a message container.
MESSAGE_CONTAINER_TYPES = ("GroupControl", "PaneControl", "ListItemControl",
                           "CustomControl", "DataItemControl", "RegionControl")

TEXT_TYPES = ("TextControl", "DocumentControl")

# A toolbar that sits just outside the message wrapper is still owned by the
# message only if it stays close and does not overlap another message.
TOOLBAR_MARGIN_X = 8
TOOLBAR_DROP = 48


@dataclass
class Node:
    """A stripped accessibility node.  Depth-first order, no UIA dependency."""

    name: str = ""
    control_type: str = ""
    rect: Rect = field(default_factory=lambda: Rect(0, 0, 0, 0))
    runtime_id: str = ""
    automation_id: str = ""
    children: list["Node"] = field(default_factory=list)
    parent: Optional["Node"] = field(default=None, repr=False)
    control: object = field(default=None, repr=False, compare=False)

    def attach(self, child: "Node") -> "Node":
        child.parent = self
        self.children.append(child)
        return child

    def walk(self) -> Iterable["Node"]:
        yield self
        for child in self.children:
            yield from child.walk()

    def ancestors(self) -> Iterable["Node"]:
        node = self.parent
        while node is not None:
            yield node
            node = node.parent

    def path(self) -> str:
        return "/".join(n.control_type for n in reversed(list(self.ancestors()))) + "/" + self.control_type


@dataclass
class Message:
    """One role-marked message container with its body text area."""

    container: Node
    role: str
    text_rect: Rect
    identity: str
    hover_point: Optional[tuple[int, int]] = None

    @property
    def top(self) -> int:
        return self.container.rect.top

    @property
    def bottom(self) -> int:
        return self.container.rect.bottom


def flatten(root: Node) -> list[Node]:
    return list(root.walk())


def label_lower(node: Node) -> str:
    return (node.name or "").strip().lower()


def is_unsafe_copy_control(node: Node) -> bool:
    label = label_lower(node)
    if any(hint in label for hint in UNSAFE_COPY_HINTS):
        return True
    # A copy control inside a code block or table container is not a message copy.
    for parent in node.ancestors():
        plabel = label_lower(parent)
        if any(word in plabel for word in ("code block", "table", "snippet", "math block")):
            return True
    return False


def is_message_copy_control(node: Node) -> bool:
    if node.control_type != "ButtonControl" and node.control_type != "MenuItemControl":
        return False
    label = label_lower(node)
    if "copy" not in label:
        return False
    if is_unsafe_copy_control(node):
        return False
    return any(hint in label for hint in MESSAGE_COPY_HINTS)


def message_copy_controls(root: Node) -> list[Node]:
    return [node for node in root.walk() if is_message_copy_control(node)]


def node_key(node: Node) -> str:
    """Stable identity for a node: runtime id, else geometry, else label."""
    if node.runtime_id:
        return node.runtime_id
    r = node.rect
    return f"{node.control_type}:{r.left},{r.top},{r.right},{r.bottom}:{node.name[:60]}"


def message_identity(container: Optional[Node]) -> str:
    if container is None:
        return ""
    return hashlib.sha256(node_key(container).encode("utf-8")).hexdigest()[:32]


def _contains(outer: Rect, inner: Rect) -> bool:
    return (outer.left <= inner.left and outer.top <= inner.top
            and outer.right >= inner.right and outer.bottom >= inner.bottom)


def _overlaps(a: Rect, b: Rect) -> bool:
    return not (a.right <= b.left or b.right <= a.left
                or a.bottom <= b.top or b.bottom <= a.top)


def _center(rect: Rect) -> tuple[int, int]:
    return ((rect.left + rect.right) // 2, (rect.top + rect.bottom) // 2)


def _inside(rect: Rect, region: Optional[Rect]) -> bool:
    if region is None:
        return True
    cx, cy = _center(rect)
    return region.contains(cx, cy)


def _expand(rect: Rect, x: int = 0, bottom: int = 0) -> Rect:
    return Rect(rect.left - x, rect.top - x, rect.right + x, rect.bottom + bottom)


def union_rect(rects: Iterable[Rect]) -> Optional[Rect]:
    valid = [r for r in rects if r.width > 0 and r.height > 0]
    if not valid:
        return None
    return Rect(min(r.left for r in valid), min(r.top for r in valid),
                max(r.right for r in valid), max(r.bottom for r in valid))


# --------------------------------------------------------------- sender role
def container_role(node: Node) -> str:
    """Return 'assistant', 'user', 'other' or 'unknown' from the node itself."""
    markers = f"{node.name or ''} {node.automation_id or ''}".strip().lower()
    if not markers:
        return "unknown"
    if any(hint in markers for hint in OTHER_ROLE_HINTS):
        return "other"
    if any(hint in markers for hint in USER_ROLE_HINTS):
        return "user"
    if any(hint in markers for hint in ASSISTANT_ROLE_HINTS):
        return "assistant"
    return "unknown"


# ----------------------------------------------------------- message parsing
def body_text_nodes(container: Node, conversation_region: Optional[Rect] = None,
                    composer_region: Optional[Rect] = None) -> list[Node]:
    """Non-empty text body nodes of a message, excluding the composer.

    The conversation region is deliberately not used as a filter: an off-screen
    newest message must still be identified so the adapter can scroll to it.
    """
    out = []
    for node in container.walk():
        if node is container:
            continue
        if node.control_type not in TEXT_TYPES:
            continue
        if not node.name.strip():
            continue
        if node.rect.width <= 0 or node.rect.height <= 0:
            continue
        if composer_region is not None and _inside(node.rect, composer_region):
            continue
        out.append(node)
    return out


def message_body_text(container: Node, conversation_region: Optional[Rect] = None,
                      composer_region: Optional[Rect] = None) -> str:
    nodes = body_text_nodes(container, conversation_region, composer_region)
    return "\n".join(node.name for node in nodes)


def code_block_texts(container: Node, conversation_region: Optional[Rect] = None,
                     composer_region: Optional[Rect] = None) -> list[str]:
    """Text bodies of code/snippet blocks inside one message."""
    out = []
    for node in container.walk():
        if node is container:
            continue
        label = label_lower(node)
        if not any(word in label for word in ("code block", "snippet", "math block", "```")):
            continue
        for sub in node.walk():
            if sub is node or sub.control_type not in TEXT_TYPES or not sub.name.strip():
                continue
            if composer_region is not None and _inside(sub.rect, composer_region):
                continue
            out.append(sub.name)
    return out


def message_primary_text(container: Node, conversation_region: Optional[Rect] = None,
                         composer_region: Optional[Rect] = None) -> str:
    """Body text of a message without nested code-block copies.

    A code block is usually exposed twice: inside the message text and again as
    its own node.  The copy is the whole message, so the duplicate node must not
    make the comparison report a missing tail.  When only code nodes exist the
    full body text is returned.
    """
    duplicate: set[int] = set()
    for node in container.walk():
        if node is container:
            continue
        label = label_lower(node)
        if not any(word in label for word in ("code block", "snippet", "math block",
                                              "```")):
            continue
        for sub in node.walk():
            if sub is not node:
                duplicate.add(id(sub))
    nodes = [n for n in body_text_nodes(container, conversation_region, composer_region)
             if id(n) not in duplicate]
    if not nodes:
        nodes = body_text_nodes(container, conversation_region, composer_region)
    return "\n".join(node.name for node in nodes)


def collect_messages(root: Node, conversation_region: Optional[Rect] = None,
                     composer_region: Optional[Rect] = None) -> list[Message]:
    """All role-marked message containers (assistant and user) in tree order.

    Off-screen messages are included so the adapter can detect that the newest
    assistant message is below the viewport and scroll to it.  The composer and
    any nested role marker are excluded.
    """
    messages: list[Message] = []
    for node in root.walk():
        if node.control_type not in MESSAGE_CONTAINER_TYPES:
            continue
        role = container_role(node)
        if role not in ("assistant", "user"):
            continue
        if any(container_role(a) in ("assistant", "user") for a in node.ancestors()):
            continue
        if composer_region is not None and _inside(node.rect, composer_region):
            continue
        if not node.runtime_id:
            # Without a stable identity a message cannot be proven across a
            # hover refresh.  Do not guess from geometry alone.
            continue
        body = body_text_nodes(node, conversation_region, composer_region)
        text_rect = union_rect(n.rect for n in body)
        if text_rect is None:
            # A role-marked container with no readable body is not usable yet.
            continue
        largest = max(body, key=lambda n: n.rect.width * n.rect.height)
        hover_point = _center(largest.rect)
        messages.append(Message(container=node, role=role, text_rect=text_rect,
                                identity=message_identity(node),
                                hover_point=hover_point))
    return messages


def newest_assistant_message(root: Node, window_rect: Rect,
                             conversation_region: Optional[Rect] = None,
                             composer_region: Optional[Rect] = None
                             ) -> tuple[Optional[Message], str]:
    """Identify the newest assistant message by hierarchy, not by screen tail.

    Returns (message, reason).  If the hierarchy does not expose an assistant
    role marker, this returns None; it never guesses that the lowest text block
    is an assistant response.
    """
    messages = collect_messages(root, conversation_region, composer_region)
    assistants = [(i, m) for i, m in enumerate(messages) if m.role == "assistant"]
    if not assistants:
        if messages:
            return None, ("no assistant message with a role marker and stable "
                          "identity was found in the accessibility tree")
        return None, ("no assistant message container was found in the "
                      "accessibility tree")
    _i, message = max(assistants,
                      key=lambda pair: (pair[1].container.rect.bottom,
                                        pair[1].container.rect.top, pair[0]))
    return message, ""


def message_visible(message: Message, conversation_region: Optional[Rect],
                    window_rect: Optional[Rect] = None) -> bool:
    """True when the message body is inside the conversation viewport and window."""
    if message.text_rect.width <= 0 or message.text_rect.height <= 0:
        return False
    cx, cy = _center(message.text_rect)
    if conversation_region is not None and not conversation_region.contains(cx, cy):
        return False
    if window_rect is not None and not window_rect.contains(cx, cy):
        return False
    return True


# --------------------------------------------------------- copy control scope
def _descendant_copy_controls(container: Node) -> list[Node]:
    return [n for n in container.walk()
            if n is not container and is_message_copy_control(n)]


def message_copy_control_for(root: Node, message: Message,
                             conversation_region: Optional[Rect] = None,
                             composer_region: Optional[Rect] = None
                             ) -> tuple[Optional[Node], str]:
    """The one message-level Copy control owned by `message`.

    Ownership proof order:
    1. a direct descendant of the message container;
    2. a control geometrically associated with the hovered message and not
       inside or overlapping any other message container.

    Two or more candidates fail closed.
    """
    direct = _descendant_copy_controls(message.container)
    if len(direct) > 1:
        return None, "the message container has ambiguous message Copy controls"
    if len(direct) == 1:
        node = direct[0]
        if not _inside(node.rect, conversation_region):
            return None, "the message Copy control is outside the conversation region"
        if composer_region is not None and _inside(node.rect, composer_region):
            return None, "the Copy control belongs to the composer, not the message"
        return node, ""

    # No direct child: allow a toolbar overlay that is geometrically bound.
    messages = collect_messages(root, conversation_region, composer_region)
    others = [m for m in messages if m.container is not message.container]
    allowed = _expand(message.container.rect, TOOLBAR_MARGIN_X, TOOLBAR_DROP)
    candidates = []
    for node in message_copy_controls(root):
        if node in direct:
            continue
        if not _inside(node.rect, conversation_region):
            continue
        if composer_region is not None and _inside(node.rect, composer_region):
            continue
        if any(anc is other.container for anc in node.ancestors() for other in others):
            continue
        if any(_overlaps(node.rect, _expand(other.container.rect, 4, 4)) for other in others):
            continue
        cx, cy = _center(node.rect)
        if not allowed.contains(cx, cy):
            continue
        if not (message.text_rect.left <= cx <= message.text_rect.right):
            continue
        candidates.append(node)
    if len(candidates) > 1:
        return None, "multiple Copy controls could belong to the hovered message"
    if len(candidates) == 1:
        return candidates[0], ""
    return None, "no message-level Copy control was found for the hovered message"


def smallest_container_with_one_copy(copy_node: Node) -> Optional[Node]:
    """Walk up until the ancestor holds exactly one message copy control."""
    best: Optional[Node] = None
    for ancestor in copy_node.ancestors():
        controls = [n for n in ancestor.walk() if is_message_copy_control(n)]
        if len(controls) == 1 and controls[0] is copy_node:
            best = ancestor
            if ancestor.rect.height >= max(60, copy_node.rect.height * 2):
                return ancestor
    return best


def newest_message_copy(root: Node, window_rect: Rect,
                        conversation_region: Optional[Rect] = None) -> Optional[Node]:
    """The message-level copy control of the newest assistant message."""
    message, _reason = newest_assistant_message(root, window_rect,
                                                conversation_region)
    if message is None:
        return None
    if not window_rect.contains(*_center(message.container.rect)):
        return None
    node, _why = message_copy_control_for(root, message, conversation_region)
    return node


def resolve_message_scope(root: Node, window_rect: Rect,
                          conversation_region: Optional[Rect] = None,
                          composer_region: Optional[Rect] = None
                          ) -> tuple[Optional[Node], Optional[Node], str]:
    """Return (copy_control, container, failure_reason)."""
    message, reason = newest_assistant_message(root, window_rect,
                                               conversation_region,
                                               composer_region)
    if message is None:
        return None, None, reason or "no assistant message was found"
    if not window_rect.contains(*_center(message.container.rect)):
        return None, None, "the newest assistant message is outside the window"
    copy_node, why = message_copy_control_for(root, message,
                                              conversation_region, composer_region)
    if copy_node is None:
        return None, None, why
    if not window_rect.contains(*_center(copy_node.rect)):
        return None, None, "the message Copy control is outside the window"
    if message.container.rect.height < 40:
        return None, None, "the message container is too small to be a whole response"
    return copy_node, message.container, ""


def newest_message_text(root: Node, conversation_region: Optional[Rect] = None) -> str:
    """Body text of the newest assistant message (UIA only, no selection)."""
    message, _reason = newest_assistant_message(root, Rect(0, 0, 100000, 100000),
                                                conversation_region)
    if message is None:
        return ""
    return message_body_text(message.container, conversation_region)


# Markdown markup that UIA usually omits and a Copy control usually keeps.  It
# is removed for the comparison only; the captured text is never changed.
_MARKUP_CHARS = "*_`#>|"


def _content_tokens(text: str) -> list[str]:
    """Comparison tokens: fence lines removed, markup trimmed, characters kept."""
    lines = [line for line in (text or "").splitlines()
             if not line.strip().startswith("```")]
    tokens = []
    for token in " ".join(lines).split():
        cleaned = token.strip(_MARKUP_CHARS)
        if cleaned:
            tokens.append(cleaned)
    return tokens


def capture_completeness_problem(copied: str, accessible: str) -> str:
    """Return '' only when `copied` is provably the whole accessible message.

    The comparison is on whitespace-separated tokens so Markdown fences and
    duplicated code bodies do not fake a difference.  Characters are not
    normalised: the caller stores the copied text exactly.

    Empty or unreadable accessible text means completeness cannot be proven, so
    the capture is refused.
    """
    if not (copied or "").strip():
        return "the captured text is empty"
    if not (accessible or "").strip():
        return ("the message body is not exposed in the accessibility tree, so the "
                "completeness of the copied text cannot be proven")
    copied_tokens = _content_tokens(copied)
    body_tokens = _content_tokens(accessible)
    if not copied_tokens:
        return "the captured text has no readable content"
    if not body_tokens:
        return ("the message body has no readable text, so completeness cannot be "
                "proven")
    if copied_tokens == body_tokens:
        return ""
    if copied_tokens[0] != body_tokens[0]:
        return "the copied text does not start at the beginning of the message"
    if copied_tokens[-1] != body_tokens[-1]:
        return "the copied text stops before the end of the message"
    index = 0
    for token in body_tokens:
        if index < len(copied_tokens) and copied_tokens[index] == token:
            index += 1
        elif token in copied_tokens:
            # A repeated accessible token (code block, toolbar text) that the
            # copied message already contains.
            continue
        else:
            return "the copied text does not match the message body"
    if index != len(copied_tokens):
        return "the copied text does not match the message body"
    return ""


def looks_like_page_transcript(text: str) -> bool:
    """Reject a whole-page copy: UI tail markers or repeated toolbars."""
    if not text:
        return False
    from .. import textutil
    for pattern in textutil.UI_TAIL_PATTERNS:
        if pattern.search(text):
            return True
    low = text.lower()
    if low.count("copy message") >= 2:
        return True
    return False


# ------------------------------------------------------- tree-only diagnostics
def tree_has_capacity_marker(root: Node, conversation_region: Optional[Rect] = None,
                             composer_region: Optional[Rect] = None) -> bool:
    """Capacity detection from UIA text nodes only; never a page copy."""
    from ..textutil import CAPACITY_MARKERS, detect_capacity
    markers = [m.lower() for m in CAPACITY_MARKERS]
    considered: list[str] = []
    for node in root.walk():
        if node.control_type not in ("TextControl", "DocumentControl",
                                     "GroupControl", "ButtonControl",
                                     "HeadingControl", "HyperlinkControl"):
            continue
        if not node.name.strip():
            continue
        cx, cy = _center(node.rect)
        if conversation_region is not None and not conversation_region.contains(cx, cy):
            continue
        if composer_region is not None and composer_region.contains(cx, cy):
            continue
        name = " ".join(node.name.lower().split())
        if any(marker in name for marker in markers):
            return True
        considered.append(node.name)
    if considered:

        return detect_capacity("\n".join(considered))
    return False


def allowance_from_tree(root: Node) -> tuple[Optional[str], Optional[str]]:
    """Read Daily hours / Session remaining labels from UIA text nodes."""
    daily = None
    session = None
    for node in root.walk():
        name = node.name or ""
        if not name:
            continue
        if daily is None:
            import re
            m = re.search(r"daily hours:?\s*(\d{1,3}:\d{2})", name, re.I)
            if m:
                daily = m.group(1)
        if session is None:
            import re
            m = re.search(r"session remaining:?\s*(\d{1,3}:\d{2})", name, re.I)
            if m:
                session = m.group(1)
        if daily and session:
            break
    return daily, session


def receipt_outside_composer(root: Node, text: str,
                             conversation_region: Optional[Rect],
                             composer_region: Optional[Rect]) -> bool:
    """Was `text` committed to the conversation, and not only left in the composer?"""
    probe = " ".join(text.split())[:80]
    if not probe:
        return False
    if composer_region is not None:
        for node in root.walk():
            if node.control_type in ("EditControl", "DocumentControl"):
                if _inside(node.rect, composer_region):
                    if probe in " ".join(node.name.split()):
                        # Text is still in the composer: not committed.
                        return False
    for node in root.walk():
        if node.control_type not in ("TextControl", "DocumentControl", "GroupControl"):
            continue
        if not _inside(node.rect, conversation_region):
            continue
        if composer_region is not None and _inside(node.rect, composer_region):
            continue
        if probe in " ".join(node.name.split()):
            return True
    return False


def oldest_new_turn(before_identity: str, identity: str, top: int,
                    previous_top: Optional[int]) -> bool:
    """Is this a genuinely newer turn than the last capture?"""
    if previous_top is not None and top <= previous_top:
        return False
    if identity == before_identity and previous_top is None:
        return False
    return True
