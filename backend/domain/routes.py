from fastapi import APIRouter

from domain import estimate_routes, inventory_routes, recheck_routes, release_routes

router = APIRouter()
for group in (inventory_routes, estimate_routes, release_routes, recheck_routes):
    router.include_router(group.router)
