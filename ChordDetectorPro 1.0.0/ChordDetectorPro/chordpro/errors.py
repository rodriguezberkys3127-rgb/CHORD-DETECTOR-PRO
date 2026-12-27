"""Errores con mensajes aptos para mostrar al usuario."""


class AppError(Exception):
    """Error esperado: su texto se muestra tal cual en la interfaz."""


class AudioError(AppError):
    pass


class ProjectError(AppError):
    pass


class Cancelled(Exception):
    """El usuario canceló el análisis."""
