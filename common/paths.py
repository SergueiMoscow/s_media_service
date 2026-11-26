"""Безопасное построение путей внутри хранилища."""
import os

from common.exceptions import BadRequest


def safe_storage_path(root: str, folder: str, filename: str | None = None) -> str:
    """
    Строит путь внутри хранилища и отклоняет попытки выйти за его пределы.

    Результат для корректных данных совпадает с прежним ``os.path.join(...)``
    байт в байт. ``realpath`` не применяется: в хранилищах могут быть симлинки.
    """
    folder = folder.lstrip('/')

    if '\0' in folder:
        raise BadRequest(error_code='invalid_path', error_message='Invalid path')
    for component in folder.split('/'):
        if component == '..':
            raise BadRequest(error_code='invalid_path', error_message='Invalid path')

    if filename is not None:
        if (
            filename == ''
            or filename == '.'
            or filename == '..'
            or '/' in filename
            or '\0' in filename
        ):
            raise BadRequest(error_code='invalid_path', error_message='Invalid path')

    if filename is None:
        return os.path.join(root, folder)
    return os.path.join(root, folder, filename)
