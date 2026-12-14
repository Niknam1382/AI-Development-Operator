"""Read-only environment check. Sends nothing. Run before the first session."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from devoperator import winput

winput.set_dpi_awareness()
from devoperator.adapters import scoping
from devoperator.adapters.chatgpt import ChatGptAdapter
from devoperator.adapters.freebuff import FreebuffAdapter
from devoperator.config import load_config


def main() -> int:
    cfg = load_config()
    freebuff = FreebuffAdapter(cfg)
    chatgpt = ChatGptAdapter(cfg)
    fb = freebuff.detect()
    ch = chatgpt.detect()
    print("Freebuff window :", "FOUND" if fb.ok else "NOT FOUND", "|", fb.detail)
    print("ChatGPT window  :", "FOUND" if ch.ok else "NOT FOUND", "|", ch.detail)
    if fb.ok:
        print("Freebuff process:", fb.process)
        print("Freebuff state  :", freebuff.button_state(), "(generating = busy)")
        daily, session = freebuff.allowance()
        print("Daily hours     :", daily or "not readable", "| session:", session or "not readable")
    if ch.ok:
        url = chatgpt.current_url()
        print("ChatGPT process :", ch.process)
        print("ChatGPT URL     :", url)
        print("Conversation   :", "yes" if "/c/" in url else "NO (open a conversation)")
        print("ChatGPT state   :", chatgpt.button_state())
        # Tree-only diagnostic: no pointer movement, no click, no clipboard use.
        tree = chatgpt._tree(fresh=True)
        copy_node, _container, why = scoping.resolve_message_scope(
            tree, chatgpt.window.rect, chatgpt._conversation_region(),
            chatgpt._composer_region()) if tree is not None else (None, None, "no tree")
        print("Copy control    :",
              f"found ({copy_node.name!r})" if copy_node is not None
              else f"NOT VISIBLE until hover ({why})")
    print("This check sent no message.")
    print("To see the interface with fake data, run: python main.py --demo")
    return 0 if (fb.ok and ch.ok) else 1


if __name__ == "__main__":
    sys.exit(main())
