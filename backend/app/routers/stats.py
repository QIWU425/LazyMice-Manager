from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from sqlalchemy import func

from backend.app.database import get_db
from backend.app.models.models import Mouse, Cage, Claimer, Primer, GenotypeRecord, User
from backend.app.models.qiwulab import CageProfile, Rack, LabConfig
from backend.app.auth import require_auth
from backend.app.services.cage_use import ABSENT, active_cage_filter

router = APIRouter(prefix="/api/stats", tags=["Stats"])
PHYSICAL_ROOMS = ('饲养区', '观察区')


def room_distribution(db, total_cages):
    """Count confirmed placements using the same racks as housing management."""
    extra = db.get(LabConfig, 'extra_rooms')
    rooms = list(dict.fromkeys([*PHYSICAL_ROOMS, *(extra.value if extra else [])]))
    counts = dict(
        db.query(Rack.room, func.count(Cage.id))
        .select_from(Cage)
        .join(CageProfile, CageProfile.cage_id == Cage.id)
        .join(Rack, Rack.id == CageProfile.rack_id)
        .filter(active_cage_filter(), Rack.room.in_(rooms), Rack.rows > 0, Rack.columns > 0,
                CageProfile.position >= 0,
                CageProfile.position < Rack.rows * Rack.columns)
        .group_by(Rack.room).all()
    )
    result = [{'room': room, 'cages': counts.get(room, 0), 'category': None, 'is_pending': False}
              for room in rooms]
    result.append({'room': '待确认位置', 'cages': total_cages - sum(counts.values()),
                   'category': None, 'is_pending': True})
    return result

@router.get("/dashboard")
def get_dashboard_stats(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_auth)
):
    total_mice = db.query(Mouse).count()
    in_cage = db.query(Mouse).join(Cage, Cage.id == Mouse.cage_id).filter(
        active_cage_filter(), func.coalesce(Mouse.status, '').notin_(ABSENT))
    in_cage_mice = in_cage.count()
    claimed_mice = db.query(Mouse).filter(Mouse.owner_id.isnot(None)).count()
    unclaimed_mice = in_cage.filter(Mouse.owner_id.is_(None), func.coalesce(Mouse.owner_name, '') == '').count()
    total_cages = db.query(Cage).filter(active_cage_filter()).count()
    total_claimers = db.query(Claimer).count()
    total_primers = db.query(Primer).count()
    total_genotypes = db.query(GenotypeRecord).count()

    rooms_data = room_distribution(db, total_cages)

    return {
        "total_mice": total_mice,
        "in_cage_mice": in_cage_mice,
        "claimed_mice": claimed_mice,
        "unclaimed_mice": unclaimed_mice,
        "total_cages": total_cages,
        "total_claimers": total_claimers,
        "total_primers": total_primers,
        "total_genotypes": total_genotypes,
        "rooms": rooms_data,
    }
