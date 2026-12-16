"""Validated, editable gel annotations and self-contained SVG exports."""
import base64
import html
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Point(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)
    x: float = Field(ge=0, le=1)
    y: float = Field(ge=0, le=1)


class GelShape(Point):
    id: str = Field(min_length=1, max_length=64, pattern=r'^[a-zA-Z0-9_-]+$')
    kind: Literal['hline', 'line', 'rect', 'ellipse', 'arrow', 'text', 'freehand']
    x2: float = Field(ge=0, le=1)
    y2: float = Field(ge=0, le=1)
    color: str = Field(default='#ff4040', pattern=r'^#[0-9a-fA-F]{6}$')
    width: float = Field(default=3, ge=1, le=12)
    text: str = Field(default='', max_length=200)
    font_size: int = Field(default=28, ge=12, le=80)
    points: list[Point] = Field(default_factory=list, max_length=500)


class GelAnnotation(BaseModel):
    model_config = ConfigDict(extra='forbid')
    image_id: int = Field(gt=0)
    width: int = Field(ge=1, le=30000)
    height: int = Field(ge=1, le=30000)
    shapes: list[GelShape] = Field(default_factory=list, max_length=200)

    @model_validator(mode='after')
    def unique_shapes(self):
        if len({s.id for s in self.shapes}) != len(self.shapes):
            raise ValueError('标注图形编号不能重复')
        return self


def annotated_svg(content: bytes, mime: str, annotation: dict) -> bytes:
    """Embed the untouched original; only generate allowlisted SVG elements."""
    a = GelAnnotation.model_validate(annotation)
    if mime not in ('image/png', 'image/jpeg', 'image/webp'):
        raise ValueError('Unsupported gel image type')
    w, h = a.width, a.height
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">',
           f'<image width="{w}" height="{h}" preserveAspectRatio="none" href="data:{mime};base64,{base64.b64encode(content).decode()}"/>']
    for s in a.shapes:
        x, y, x2, y2 = s.x*w, s.y*h, s.x2*w, s.y2*h
        stroke = s.width*w/1000
        style = f'stroke="{s.color}" stroke-width="{stroke:g}" fill="none" stroke-linecap="round" stroke-linejoin="round"'
        if s.kind in ('line', 'hline', 'arrow'):
            if s.kind == 'hline': y2 = y
            marker = ''
            if s.kind == 'arrow':
                out.append(f'<defs><marker id="arrow-{s.id}" markerWidth="10" markerHeight="10" refX="9" refY="5" orient="auto"><path d="M1,1 L9,5 L1,9" fill="none" stroke="{s.color}" stroke-width="1.5"/></marker></defs>')
                marker = f' marker-end="url(#arrow-{s.id})"'
            out.append(f'<line x1="{x:g}" y1="{y:g}" x2="{x2:g}" y2="{y2:g}" {style}{marker}/>')
        elif s.kind == 'rect':
            out.append(f'<rect x="{min(x,x2):g}" y="{min(y,y2):g}" width="{abs(x2-x):g}" height="{abs(y2-y):g}" {style}/>')
        elif s.kind == 'ellipse':
            out.append(f'<ellipse cx="{(x+x2)/2:g}" cy="{(y+y2)/2:g}" rx="{abs(x2-x)/2:g}" ry="{abs(y2-y)/2:g}" {style}/>')
        elif s.kind == 'freehand':
            points = ' '.join(f'{p.x*w:g},{p.y*h:g}' for p in s.points)
            out.append(f'<polyline points="{points}" {style}/>')
        elif s.kind == 'text':
            out.append(f'<text x="{x:g}" y="{y:g}" fill="{s.color}" font-size="{s.font_size*w/1000:g}" font-family="Arial, sans-serif" dominant-baseline="hanging" xml:space="preserve">{html.escape(s.text)}</text>')
    out.append('</svg>')
    return ''.join(out).encode('utf-8')
