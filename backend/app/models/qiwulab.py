"""QiWuLab extensions, kept separate from the upstream archive tables."""
from datetime import datetime
from sqlalchemy import Column, Integer, String, Text, JSON, Boolean, ForeignKey, DateTime, UniqueConstraint
from backend.app.database import Base


class LabConfig(Base):
    __tablename__ = 'qiwulab_config'
    key = Column(String(64), primary_key=True)
    value = Column(JSON, nullable=False)


class MouseProfile(Base):
    __tablename__ = 'qiwulab_mouse_profiles'
    mouse_id = Column(Integer, ForeignKey('mice.id', ondelete='CASCADE'), primary_key=True)
    responsible = Column(String(64), default='')
    generation = Column(String(64), default='')
    gene_results = Column(JSON, default=dict)
    tail_sampled_at = Column(String(32), nullable=True)
    tail_excluded = Column(Boolean, default=False)


class Rack(Base):
    __tablename__ = 'qiwulab_racks'
    id = Column(Integer, primary_key=True)
    room = Column(String(64), nullable=False)
    name = Column(String(64), nullable=False)
    rows = Column(Integer, default=0)
    columns = Column(Integer, default=0)
    __table_args__ = (UniqueConstraint('room', 'name'),)


class CageProfile(Base):
    __tablename__ = 'qiwulab_cage_profiles'
    cage_id = Column(Integer, ForeignKey('cages.id', ondelete='CASCADE'), primary_key=True)
    rack_id = Column(Integer, ForeignKey('qiwulab_racks.id'), nullable=True)
    position = Column(Integer, nullable=True)
    kind = Column(String(32), default='同性笼')
    treatment = Column(Text, default='')
    __table_args__ = (UniqueConstraint('rack_id', 'position'),)


class CageRelease(Base):
    __tablename__ = 'qiwulab_cage_releases'
    cage_id = Column(Integer, ForeignKey('cages.id', ondelete='CASCADE'), primary_key=True)
    cleared_on = Column(String(10), nullable=False)
    released_at = Column(DateTime, nullable=True, index=True)
    released_by = Column(String(64), nullable=False, default='')
    reason = Column(String(128), nullable=False, default='')
    rack_label = Column(String(256), nullable=False, default='')


class Litter(Base):
    __tablename__ = 'qiwulab_litters'
    id = Column(Integer, primary_key=True)
    cage_id = Column(Integer, ForeignKey('cages.id', ondelete='SET NULL'), nullable=True)
    birth_date = Column(String(10), nullable=False)
    count = Column(Integer, nullable=False)
    quantity_unknown = Column(Boolean, nullable=False, default=False)
    tagged_count = Column(Integer, default=0)
    strain = Column(String(128), default='')
    parents = Column(String(256), default='')
    generation = Column(String(64), default='')
    notes = Column(Text, default='')
    tail_excluded = Column(Boolean, default=False)


class MouseProcedure(Base):
    __tablename__ = 'qiwulab_mouse_procedures'
    id = Column(Integer, primary_key=True)
    mouse_id = Column(Integer, ForeignKey('mice.id', ondelete='CASCADE'), index=True, nullable=False)
    purpose = Column(String(256), nullable=False)
    treatment_at = Column(String(32), nullable=True)
    removed_at = Column(String(32), nullable=True)
    notes = Column(Text, default='')
    operator = Column(String(64), nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)


class GenotypingBatch(Base):
    __tablename__ = 'qiwulab_genotyping_batches'
    id = Column(Integer, primary_key=True)
    title = Column(String(160), nullable=False)
    strain = Column(String(128), nullable=False)
    owner = Column(String(64), nullable=False)
    data = Column(JSON, nullable=False, default=dict)
    version = Column(Integer, nullable=False, default=1)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class GelBoard(Base):
    """One private working canvas can feed several single-strain batches."""
    __tablename__ = 'qiwulab_gel_boards'
    id = Column(String(32), primary_key=True)
    owner = Column(String(64), nullable=False, index=True)
    version = Column(Integer, nullable=False, default=1)
    recorded_on = Column(String(10), nullable=False)
    samples = Column(JSON, nullable=False)
    sources = Column(JSON, nullable=False, default=list)
    document = Column(JSON, nullable=False)
    exports = Column(JSON, nullable=False, default=dict)
    archive = Column(JSON, nullable=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class GenotypingImage(Base):
    __tablename__ = 'qiwulab_genotyping_images'
    id = Column(Integer, primary_key=True)
    batch_id = Column(Integer, ForeignKey('qiwulab_genotyping_batches.id', ondelete='CASCADE'), nullable=False)
    page_id = Column(String(64), nullable=False)
    path = Column(Text, nullable=False)
    original_name = Column(Text, nullable=False)
    content_type = Column(String(64), nullable=False)
    uploaded_at = Column(DateTime, default=datetime.utcnow)


class ColonyNote(Base):
    __tablename__ = 'qiwulab_colony_notes'
    id = Column(Integer, primary_key=True)
    mouse_id = Column(Integer, ForeignKey('mice.id', ondelete='SET NULL'), nullable=True, index=True)
    cage_id = Column(Integer, ForeignKey('cages.id', ondelete='SET NULL'), nullable=True, index=True)
    text = Column(Text, nullable=False)
    author = Column(String(64), nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    color = Column(String(16), nullable=False, default='')
    deleted_at = Column(DateTime, nullable=True)
    deleted_by = Column(String(64), nullable=False, default='', server_default='')
    version = Column(Integer, nullable=False, default=1, server_default='1')


class MouseStatusEvent(Base):
    """Treatment / husbandry status history (剪尾、离乳、交配、HFD…); latest one is current."""
    __tablename__ = 'qiwulab_mouse_status_events'
    id = Column(Integer, primary_key=True)
    mouse_id = Column(Integer, ForeignKey('mice.id', ondelete='CASCADE'), index=True, nullable=False)
    kind = Column(String(32), nullable=False)
    on_date = Column(String(10), nullable=True)
    note = Column(Text, default='')
    source = Column(String(16), nullable=False, default='manual')
    author = Column(String(64), nullable=False, default='')
    created_at = Column(DateTime, default=datetime.utcnow)


class StrainTransfer(Base):
    __tablename__ = 'qiwulab_strain_transfers'
    id = Column(Integer, primary_key=True)
    source_strain = Column(String(128), nullable=False)
    target_strain = Column(String(128), nullable=False)
    mouse_ids = Column(JSON, nullable=False)
    snapshot = Column(JSON, nullable=False)
    target_cage_id = Column(Integer, ForeignKey('cages.id', ondelete='SET NULL'), nullable=True)
    requester = Column(String(64), nullable=False)
    reason = Column(Text, nullable=False)
    status = Column(String(16), default='pending', nullable=False)
    reviewer = Column(String(64), nullable=True)
    decision_note = Column(Text, default='')
    created_at = Column(DateTime, default=datetime.utcnow)
    reviewed_at = Column(DateTime, nullable=True)


class SourceArchive(Base):
    __tablename__ = 'qiwulab_source_archive'
    id = Column(Integer, primary_key=True)
    strain = Column(String(128), nullable=False, index=True)
    mouse_id = Column(Integer, ForeignKey('mice.id', ondelete='SET NULL'), nullable=True, index=True)
    source_key = Column(String(512), unique=True, nullable=False)
    category = Column(String(32), nullable=False)
    payload = Column(JSON, nullable=False)


class WorkPlan(Base):
    __tablename__ = 'qiwulab_work_plans'
    id = Column(Integer, primary_key=True)
    owner = Column(String(64), nullable=False, index=True)
    scheduled_on = Column(String(10), nullable=False)
    strains = Column(JSON, nullable=False, default=list)
    items = Column(JSON, nullable=False, default=list)
    excluded_feeding = Column(JSON, nullable=False, default=list)
    version = Column(Integer, nullable=False, default=1)
    archived = Column(Boolean, nullable=False, default=False)
    status_data = Column(JSON, nullable=False, default=dict)
    created_at = Column(DateTime, default=datetime.utcnow)


class EarReservation(Base):
    __tablename__ = 'qiwulab_ear_reservations'
    id = Column(Integer, primary_key=True)
    plan_id = Column(Integer, ForeignKey('qiwulab_work_plans.id'), nullable=False)
    item_key = Column(String(64), unique=True, nullable=False)
    prefix = Column(String(16), nullable=False, index=True)
    first = Column(Integer, nullable=True)
    last = Column(Integer, nullable=True)
    width = Column(Integer, nullable=False, default=1)
    closed = Column(Boolean, nullable=False, default=False)
    predecessor_item_key = Column(String(64), nullable=True)
    planned_count = Column(Integer, nullable=True)


class EmergencyIncident(Base):
    """An infection / contamination event and how the lab handled it."""
    __tablename__ = 'qiwulab_emergency_incidents'
    id = Column(Integer, primary_key=True)
    title = Column(String(160), nullable=False)
    pathogen = Column(String(128), nullable=False, default='')
    status = Column(String(16), nullable=False, default='监测中')
    discovered_on = Column(String(10), nullable=False)
    closed_on = Column(String(10), nullable=True)
    rooms = Column(JSON, nullable=False, default=list)
    description = Column(Text, default='')
    checklist = Column(JSON, nullable=False, default=dict)
    created_by = Column(String(64), nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    version = Column(Integer, nullable=False, default=1)


class EmergencyCage(Base):
    """Current infection assessment of one cage within an incident."""
    __tablename__ = 'qiwulab_emergency_cages'
    id = Column(Integer, primary_key=True)
    incident_id = Column(Integer, ForeignKey('qiwulab_emergency_incidents.id', ondelete='CASCADE'), nullable=False, index=True)
    cage_id = Column(Integer, ForeignKey('cages.id', ondelete='SET NULL'), nullable=True)
    cage_code = Column(String(64), nullable=False)
    strain = Column(String(128), default='')
    state = Column(String(16), nullable=False, default='未检测')
    note = Column(Text, default='')
    updated_by = Column(String(64), default='')
    updated_at = Column(DateTime, default=datetime.utcnow)
    __table_args__ = (UniqueConstraint('incident_id', 'cage_id'),)


class EmergencyTest(Base):
    __tablename__ = 'qiwulab_emergency_tests'
    id = Column(Integer, primary_key=True)
    incident_id = Column(Integer, ForeignKey('qiwulab_emergency_incidents.id', ondelete='CASCADE'), nullable=False, index=True)
    cage_id = Column(Integer, ForeignKey('cages.id', ondelete='SET NULL'), nullable=True)
    cage_code = Column(String(64), default='')
    mouse_codes = Column(Text, default='')
    sampled_on = Column(String(10), nullable=False)
    sample_type = Column(String(32), default='')
    method = Column(String(64), default='')
    target = Column(String(128), default='')
    result = Column(String(16), nullable=False, default='待结果')
    notes = Column(Text, default='')
    author = Column(String(64), nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)


class EmergencyLog(Base):
    __tablename__ = 'qiwulab_emergency_logs'
    id = Column(Integer, primary_key=True)
    incident_id = Column(Integer, ForeignKey('qiwulab_emergency_incidents.id', ondelete='CASCADE'), nullable=False, index=True)
    action = Column(String(32), nullable=False)
    detail = Column(JSON, nullable=False, default=dict)
    author = Column(String(64), nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)


class DutyDay(Base):
    """Animal-room duty roster: who goes in on a given day."""
    __tablename__ = 'qiwulab_duty_days'
    on_date = Column(String(10), primary_key=True)
    people = Column(JSON, nullable=False, default=list)   # [{"username": "...", "name": "..."}]
    note = Column(Text, default='')
    updated_by = Column(String(64), default='')
    updated_at = Column(DateTime, default=datetime.utcnow)


class MouseMark(Base):
    """A coloured flag on a mouse, e.g. 备选繁殖 for a young mouse with the wanted genotype."""
    __tablename__ = 'qiwulab_mouse_marks'
    id = Column(Integer, primary_key=True)
    mouse_id = Column(Integer, ForeignKey('mice.id', ondelete='CASCADE'), index=True, nullable=False)
    label = Column(String(32), nullable=False)
    color = Column(String(16), nullable=False, default='blue')
    note = Column(Text, default='')
    author = Column(String(64), nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    removed_at = Column(DateTime, nullable=True)
    removed_by = Column(String(64), nullable=True)
