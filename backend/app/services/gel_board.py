"""Validation for a manual gel board. Physical lanes are not sample row numbers."""
from typing import Annotated, Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator

from backend.app.services.genotype_service import has_genotype_result

Key = Annotated[str, Field(pattern=r'^[A-Za-z0-9_-]{1,64}$')]
Unit = Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)]
Span = Annotated[float, Field(gt=0, le=1, allow_inf_nan=False)]
Point = tuple[Unit, Unit]
Box = tuple[Unit, Unit, Span, Span]
MouseId = Annotated[int, Field(gt=0, strict=True)]


class Model(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False, str_strip_whitespace=True)


class Start(Model):
    class Selection(Model):
        id: MouseId
        mouse_code: str = Field(min_length=1, max_length=64)
        strain: str = Field(min_length=1, max_length=128)

    samples: list[Selection] = Field(min_length=1, max_length=500)


class Mask(Model):
    points: list[Point] = Field(min_length=3, max_length=512)
    keep: bool


class Stroke(Model):
    color: str = Field(pattern=r'^#[a-fA-F0-9]{6}$')
    width: float = Field(ge=1, le=14)
    points: list[Point] = Field(min_length=2, max_length=512)


class Lane(Model):
    id: Key
    x: Unit
    width: Span
    role: Literal['mouse', 'Marker', 'PC', 'NC', 'empty'] = 'mouse'
    mouse_id: MouseId | None = None
    result: str = Field('', max_length=64)

    @model_validator(mode='after')
    def validate_binding(self):
        if self.role != 'mouse' and (self.mouse_id or self.result):
            raise ValueError('对照和空孔不能绑定小鼠或携带判读结果')
        if self.result and (not self.mouse_id or not has_genotype_result(self.result)
                            or any(ord(c) < 32 for c in self.result)
                            or self.result in ('?', '？', '未知', 'Marker', 'PC', 'NC', 'empty')):
            raise ValueError('请先绑定鼠号，待测结果请留空')
        return self


class ImageStep(Model):
    """Non-destructive rotation and crop, in that order. Beta 1 had fixed bounds."""
    rotation: float = Field(0, ge=-180, le=180)
    expanded: bool = False
    crop: Box = (0, 0, 1, 1)

    @model_validator(mode='after')
    def check_crop(self):
        x, y, w, h = self.crop
        if x + w > 1.000001 or y + h > 1.000001:
            raise ValueError('裁剪区域超出图像')
        return self


class Band(Model):
    label: str = Field(min_length=1, max_length=64)
    size: str = Field(pattern=r'^[1-9][0-9]*(\+[1-9][0-9]*)*$', max_length=100)

    @model_validator(mode='after')
    def check_label(self):
        if (not has_genotype_result(self.label) or any(ord(c) < 32 for c in self.label)
                or self.label in ('?', '？', '未知', 'Marker', 'PC', 'NC', 'empty')):
            raise ValueError('请填写有效的基因型')
        return self


def band_names(bands):
    names = {b.label.lower() for b in bands}
    if len(names) != len(bands):
        raise ValueError('基因型不能重复')
    return names


class BandTemplate(Model):
    strain: str = Field(min_length=1, max_length=128)
    gene: str = Field(min_length=1, max_length=64)
    revision: int = Field(ge=0, strict=True)
    bands: list[Band] = Field(min_length=1, max_length=100)

    @model_validator(mode='after')
    def check_bands(self):
        band_names(self.bands)
        return self


class Piece(ImageStep):
    id: Key
    source: Key
    x: float = Field(ge=-100000, le=100000)
    y: float = Field(ge=-100000, le=100000)
    box: Box
    masks: list[Mask] = Field(default_factory=list, max_length=64)
    strain: str = Field('', max_length=128)
    gene: str = Field('', max_length=64)
    steps: list[ImageStep] = Field(default_factory=list, max_length=32)
    brightness: int = Field(100, ge=10, le=250)
    contrast: int = Field(100, ge=10, le=250)
    invert: bool = False
    marks: list[Stroke] = Field(default_factory=list, max_length=100)
    locked: bool = False
    lanes: list[Lane] = Field(default_factory=list, max_length=100)
    reference: str = Field('', max_length=180)
    bands: list[Band] = Field(default_factory=list, max_length=100)

    @model_validator(mode='after')
    def check_bounds(self):
        x, y, w, h = self.box
        if x + w > 1.000001 or y + h > 1.000001:
            raise ValueError('切割区域超出原图')
        if self.bands:
            band_names(self.bands)
            if not self.strain or not self.gene:
                raise ValueError('请先确认品系和基因再设置条带大小')
        if not self.strain and (self.gene or self.lanes or self.locked):
            raise ValueError('未归类切片不能携带样本')
        if len({lane.id for lane in self.lanes}) != len(self.lanes):
            raise ValueError('泳道编号重复')
        if self.locked:
            if not self.lanes or not self.gene:
                raise ValueError('请确认检测基因和泳道')
            edge = 0
            for lane in self.lanes:
                if lane.x - lane.width/2 < edge - .000001 or lane.x + lane.width/2 > 1.000001:
                    raise ValueError('泳道重叠、越界或顺序不正确，请调整后锁定')
                edge = lane.x + lane.width/2
        if not self.locked and any(l.mouse_id or l.result for l in self.lanes):
            raise ValueError('请先锁定泳道')
        return self

    def pixels(self):
        # Lane labels remain structured metadata. They never obscure the slice.
        return self.model_dump(mode='json', exclude={'x','y','gene','locked','lanes','reference','bands'})


class DetectionTarget(Model):
    strain: str = Field(min_length=1, max_length=128)
    gene: str = Field(min_length=1, max_length=64, pattern=r'^[^\x00-\x1f\x7f]+$')


class Layout(Model):
    title: str = Field(min_length=1, max_length=120)
    order: list[MouseId] = Field(min_length=1, max_length=500)
    pieces: list[Piece] = Field(max_length=120)
    targets: list[DetectionTarget] = Field(max_length=120)


def with_targets(document):
    """Older boards used the assigned slices as the only record of selected genes."""
    if 'targets' in document:
        return document
    pairs = dict.fromkeys((p['strain'], p['gene']) for p in document['pieces']
                          if p.get('strain') and p.get('gene'))
    return dict(document, targets=[dict(strain=s, gene=g) for s, g in pairs])


def validate_layout(layout, samples, sources, final=False):
    """Retests may replace a previous batch, never collide inside a board."""
    by_id = {s['id']: s for s in samples}
    if set(by_id) != set(layout.order) or len(layout.order) != len(by_id):
        raise HTTPException(422, '上样顺序必须包含每只选定小鼠一次')
    strains = {s['strain'] for s in samples}
    if len({p.id for p in layout.pieces}) != len(layout.pieces):
        raise HTTPException(422, '切片编号重复')
    source_ids = {s['id'] for s in sources}
    if any(p.source not in source_ids for p in layout.pieces):
        raise HTTPException(422, '切片引用了其他画板的原图')
    seen = set()
    grouped = {}
    for target in layout.targets:
        if target.strain not in strains:
            raise HTTPException(422, '检测项必须属于本次已选小鼠的品系')
        genes = grouped.setdefault(target.strain, {})
        if target.gene in genes:
            raise HTTPException(422, '同一品系的检测项不能重复')
        if len(genes) >= 20:
            raise HTTPException(422, '每个品系最多选择20个检测项')
        genes[target.gene] = []
    for piece in layout.pieces:
        if not piece.strain:
            continue
        if piece.strain not in strains:
            raise HTTPException(422, '切片品系与样本不匹配')
        if not piece.gene and not final:
            # Only an existing unlabelled beta.1/2 draft can stay in this state.
            # The write endpoint verifies the identity against the prior layout.
            continue
        if piece.gene not in grouped.get(piece.strain, {}):
            raise HTTPException(422, f'{piece.strain} · {piece.gene} 未勾选检测，不能分配胶片')
        if final and (not piece.locked or not any(l.result for l in piece.lanes)):
            raise HTTPException(422, '每张已分配切片都需要锁定泳道并至少完成一项判读')
        if final or piece.bands:
            expected = band_names(piece.bands)
            if any(l.result and l.result.lower() not in expected for l in piece.lanes):
                raise HTTPException(422, f'{piece.strain} · {piece.gene} 请补齐已判读基因型的条带大小')
        images = grouped[piece.strain][piece.gene]
        images.append(piece)
        if len(images) > 20:
            raise HTTPException(422, '每个检测项最多20张切片')
        for lane in piece.lanes:
            if not lane.mouse_id:
                continue
            if by_id.get(lane.mouse_id, {}).get('strain') != piece.strain:
                raise HTTPException(422, '泳道小鼠不属于此品系或本次选择')
            key = (lane.mouse_id, piece.gene)
            if key in seen:
                raise HTTPException(422, '同一只小鼠在同一基因只能绑定一个泳道')
            seen.add(key)
    if final:
        for strain, genes in grouped.items():
            for gene, pieces in genes.items():
                if not pieces:
                    raise HTTPException(422, f'{strain} · {gene} 还没有胶片，请分配胶片或取消勾选')
    if final and not grouped:
        raise HTTPException(422, '请先将胶片拖入品系并完成人工判读')
    return grouped
