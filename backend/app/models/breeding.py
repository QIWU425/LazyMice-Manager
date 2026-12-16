"""Breeding history is distinct from the operational, untagged-litter queue."""
from datetime import datetime
from sqlalchemy import Column, Integer, String, Text, JSON, DateTime, ForeignKey
from backend.app.database import Base


class BreedingCycle(Base):
    __tablename__ = 'qiwulab_breeding_cycles'
    id = Column(Integer, primary_key=True)
    strain = Column(String(128), nullable=False, index=True)
    cage_id = Column(Integer, ForeignKey('cages.id', ondelete='SET NULL'), nullable=True, index=True)
    mating_date = Column(String(10), nullable=True, index=True)
    parents = Column(JSON, nullable=False, default=list)
    notes = Column(Text, nullable=False, default='')
    source_refs = Column(JSON, nullable=False, default=list)
    version = Column(Integer, nullable=False, default=1)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class BreedingLitter(Base):
    __tablename__ = 'qiwulab_breeding_litters'
    id = Column(Integer, primary_key=True)
    cycle_id = Column(Integer, ForeignKey('qiwulab_breeding_cycles.id', ondelete='CASCADE'), nullable=False, index=True)
    label = Column(String(32), nullable=False, default='')
    birth_date = Column(String(10), nullable=True, index=True)
    total_count = Column(Integer, nullable=True)
    male_count = Column(Integer, nullable=True)
    female_count = Column(Integer, nullable=True)
    state = Column(String(16), nullable=False, default='historical')
    raw_text = Column(Text, nullable=False, default='')
    notes = Column(Text, nullable=False, default='')
    source_refs = Column(JSON, nullable=False, default=list)
    version = Column(Integer, nullable=False, default=1)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class BreedingLitterLink(Base):
    __tablename__ = 'qiwulab_breeding_litter_links'
    breeding_litter_id = Column(Integer, ForeignKey('qiwulab_breeding_litters.id', ondelete='CASCADE'), primary_key=True)
    litter_id = Column(Integer, ForeignKey('qiwulab_litters.id', ondelete='CASCADE'), nullable=False, unique=True)
