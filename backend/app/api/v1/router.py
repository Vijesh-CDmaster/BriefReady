"""Aggregate router for /api/v1 endpoints."""

from fastapi import APIRouter

from app.api.v1.endpoints import (
    analysis,
    auth,
    briefs,
    changes,
    clarifications,
    classification,
    dependencies,
    health,
    monitoring,
    projects,
    reports,
    risks,
    scope,
    sources,
)

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(projects.router)
api_router.include_router(sources.router)
api_router.include_router(analysis.router)
api_router.include_router(scope.router)
api_router.include_router(briefs.router)
api_router.include_router(clarifications.router)
api_router.include_router(changes.router)
api_router.include_router(monitoring.router)
api_router.include_router(reports.router)
api_router.include_router(risks.router)
api_router.include_router(dependencies.router)
api_router.include_router(classification.router)
