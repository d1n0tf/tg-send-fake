from aiogram import Router

from .main import router as main_router


root_router = Router()
root_router.include_router(main_router)
