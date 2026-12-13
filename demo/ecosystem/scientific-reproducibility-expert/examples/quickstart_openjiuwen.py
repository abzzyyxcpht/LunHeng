"""Quickstart: Register ScientificReproducibilityExpert tools into an openJiuwen ReActAgent."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from reproducibility_expert import (
    build_openjiuwen_expert_tools,
    get_expert_profile,
)


def demo_register():
    profile = get_expert_profile()
    tools = build_openjiuwen_expert_tools()
    print('Expert ID:', profile['id'])
    print('Expert Name:', profile['name'])
    print('Exported openJiuwen LocalFunction tools:', [t.card.name for t in tools])


if __name__ == '__main__':
    demo_register()
