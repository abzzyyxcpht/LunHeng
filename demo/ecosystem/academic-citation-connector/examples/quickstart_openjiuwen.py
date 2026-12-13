"""Quickstart: Register AcademicCitationConnector tools into an openJiuwen ReActAgent."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from academic_citation_connector import AcademicCitationConnector


def demo_register():
    connector = AcademicCitationConnector()
    tools = connector.as_openjiuwen_tools()
    print('Exported openJiuwen LocalFunction tools:', [t.card.name for t in tools])


if __name__ == '__main__':
    demo_register()
