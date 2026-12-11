"""Render the DEMO deck into PDF and page PNGs with installed PowerPoint."""
from pathlib import Path
import win32com.client

ROOT = Path(__file__).resolve().parents[1]
NAME = "论衡LunHeng_不爱吃冻梨_DEMO答辩"
SOURCE = ROOT/"output"/f"{NAME}.pptx"
PREVIEW = ROOT/"build/materials/slides"


def main():
    PREVIEW.mkdir(parents=True, exist_ok=True)
    app = win32com.client.DispatchEx("PowerPoint.Application")
    presentation = None
    try:
        presentation = app.Presentations.Open(str(SOURCE), WithWindow=False)
        presentation.SaveAs(str(SOURCE.with_suffix(".pdf")), 32)
        for i in range(1, presentation.Slides.Count+1):
            presentation.Slides(i).Export(str(PREVIEW/f"slide_{i:02}.png"), "PNG", 1600, 900)
        print(f"Rendered {presentation.Slides.Count} slides: {SOURCE.with_suffix('.pdf')}")
    finally:
        if presentation is not None:
            presentation.Close()
        app.Quit()


if __name__ == "__main__":
    main()
