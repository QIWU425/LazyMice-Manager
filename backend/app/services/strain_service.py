import re
from typing import Optional, Dict, Any
from sqlalchemy.orm import Session
from sqlalchemy import func
from backend.app.models.models import Strain, Mouse, Cage, GenotypeRecord

# Optional, reviewed deployment aliases. An empty installation learns the first
# spelling supplied by its users and does not impose another facility's labels.
CANONICAL_STRAIN_MAP: Dict[str, str] = {}


def configured_panels(db: Session):
    from backend.app.models.qiwulab import LabConfig
    row = db.get(LabConfig, 'settings')
    panels = row.value.get('strain_genes', {}) if row and isinstance(row.value, dict) else {}
    if not isinstance(panels, dict):
        return {}
    return {name: genes for name, genes in panels.items()
            if isinstance(name, str) and name.strip() and isinstance(genes, list)
            and all(isinstance(g, str) and g.strip() for g in genes)}


def _marker_key(value):
    return re.sub(r'[\s_-]+', '', value.casefold())


_OUTCOME = re.compile(
    r'^(.+?)(?:\s*[-_:：]\s*|\s+)(?:wt|het|hom|pos|neg|positive|negative|'
    r'阴性|阳性|纯合子?|杂合子?|野生型|[+-]/[+-])$', re.I
)


def infer_strain_from_genotypes(*genotypes: Optional[str], panels=None) -> str:
    """Only infer an otherwise missing legacy value from one unique configured trio."""
    if not panels or len(genotypes) != 3:
        return ''
    keys = set()
    for result in genotypes:
        value = str(result or '').strip()
        match = _OUTCOME.fullmatch(value)
        if not match:
            return ''
        keys.add(_marker_key(match[1]))
    if len(keys) != 3 or '' in keys:
        return ''
    matches = [name for name, genes in panels.items()
               if len(genes) == 3 and {_marker_key(g) for g in genes} == keys]
    return matches[0] if len(matches) == 1 else ''


def backfill_triple_transgenic_strains(db: Session) -> int:
    """Repair missing legacy strain fields without replacing explicit names or results."""
    panels = configured_panels(db)
    if not any(len(genes) == 3 for genes in panels.values()):
        return 0
    records = db.query(GenotypeRecord).filter(
        GenotypeRecord.genotype_3.isnot(None),
        GenotypeRecord.genotype_3 != "",
    ).all()
    repaired = 0
    for record in records:
        inferred = infer_strain_from_genotypes(record.genotype_1, record.genotype_2, record.genotype_3, panels=panels)
        if not inferred:
            continue
        mouse = record.mouse
        if mouse is None and record.mouse_id is None and record.mouse_code:
            # A reused ear tag alone cannot disambiguate historical individuals.
            possible = db.query(Mouse).filter(Mouse.mouse_code == record.mouse_code).limit(2).all()
            mouse = possible[0] if len(possible) == 1 else None
        record_strain = (record.strain or "").strip()
        mouse_strain = (mouse.strain or "").strip() if mouse else ""
        if not record_strain:
            record.strain = mouse_strain or inferred
            record_strain = record.strain
            repaired += 1
        if mouse and not mouse_strain:
            mouse.strain = record_strain
            repaired += 1
    db.flush()
    return repaired


def get_or_create_strain_record(db: Session, target_name: str) -> Strain:
    """Safely get or create a Strain record without IntegrityError on unique name constraint"""
    target_name = target_name.strip()
    # 1. Exact match
    s = db.query(Strain).filter(Strain.name == target_name).first()
    if s:
        return s
    # 2. Case-insensitive match
    s = db.query(Strain).filter(func.lower(Strain.name) == target_name.lower()).first()
    if s:
        if s.name != target_name:
            s.name = target_name
            try:
                db.flush()
            except Exception:
                db.rollback()
        return s
    # 3. Create new
    try:
        s = Strain(name=target_name)
        db.add(s)
        db.flush()
        return s
    except Exception:
        db.rollback()
        s = db.query(Strain).filter(func.lower(Strain.name) == target_name.lower()).first()
        if not s:
            s = db.query(Strain).filter(Strain.name == target_name).first()
        return s

def normalize_strain_name(db: Session, raw_name: Optional[str]) -> str:
    """
    Use registered spelling when input differs only by letter case.
    Ensures canonical capitalization is preserved across Excel imports and mouse creations.
    """
    if not raw_name:
        return ""
    clean = str(raw_name).strip()
    if clean in ["/", "无", "None", "nan", "-", "不详", "不明"]:
        return ""

    lower_key = clean.lower()

    # 1. Check known canonical standard mapping
    if lower_key in CANONICAL_STRAIN_MAP:
        canonical_name = CANONICAL_STRAIN_MAP[lower_key]
        get_or_create_strain_record(db, canonical_name)
        return canonical_name

    # 2. Check if a strain already exists in DB matching case-insensitively
    existing = db.query(Strain).filter(func.lower(Strain.name) == lower_key).first()
    if existing:
        return existing.name

    # 3. Check Mouse or Cage for pre-existing casing
    m = db.query(Mouse.strain).filter(func.lower(Mouse.strain) == lower_key).first()
    if m and m[0]:
        canonical_name = m[0]
        get_or_create_strain_record(db, canonical_name)
        return canonical_name

    # 4. Brand new strain - register to Strain table
    get_or_create_strain_record(db, clean)
    return clean

def sync_and_normalize_all_strains(db: Session) -> Dict[str, Any]:
    """
    Run database migration to merge all case-inconsistent strains
    across mice, cages, and genotype_records.
    """
    merged_count = 0
    repaired_count = backfill_triple_transgenic_strains(db)

    # 1. Gather all strains currently in mice, cages, genotypes
    mice_strains = db.query(Mouse.strain).filter(Mouse.strain != "").distinct().all()
    cage_strains = db.query(Cage.strain).filter(Cage.strain != "").distinct().all()
    gt_strains = db.query(GenotypeRecord.strain).filter(GenotypeRecord.strain != "").distinct().all()

    all_raw = set([r[0] for r in mice_strains if r[0]]) | \
              set([r[0] for r in cage_strains if r[0]]) | \
              set([r[0] for r in gt_strains if r[0]])

    for raw in all_raw:
        canonical = normalize_strain_name(db, raw)
        if canonical and canonical != raw:
            # Update mice
            db.query(Mouse).filter(Mouse.strain == raw).update({Mouse.strain: canonical}, synchronize_session=False)
            # Update cages
            db.query(Cage).filter(Cage.strain == raw).update({Cage.strain: canonical}, synchronize_session=False)
            # Update genotype records
            db.query(GenotypeRecord).filter(GenotypeRecord.strain == raw).update({GenotypeRecord.strain: canonical}, synchronize_session=False)
            merged_count += 1

    # Ensure all distinct strains have entries in Strain table
    distinct_strains = db.query(Mouse.strain).filter(Mouse.strain != "").distinct().all()
    for s_row in distinct_strains:
        s_name = s_row[0]
        if s_name:
            lower_k = s_name.lower()
            st = db.query(Strain).filter(func.lower(Strain.name) == lower_k).first()
            if not st:
                db.add(Strain(name=s_name))

    db.commit()
    return {"merged_count": merged_count, "repaired_count": repaired_count}
