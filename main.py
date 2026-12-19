import hashlib
import json
import logging
import threading
import time
from typing import Annotated, Any, Literal, Optional

from fastapi import APIRouter, Depends, FastAPI, Header, Path, Query, Request, Response, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from starlette.exceptions import HTTPException as StarletteHTTPException


# ==================== Модели ====================

class Book:
    """Книга в каталоге библиотеки.

    Атрибуты:
        id: Уникальный идентификатор, назначается автоматически при создании.
        title: Название книги.
        author: Автор книги.
        year: Год издания.
        genre: Жанр книги.
        rating: Рейтинг от 0 до 5.
        available: Признак доступности книги.
    """

    _next_id = 1

    def __init__(self, title, author, year, genre, rating, available=True):
        """Создаёт книгу и автоматически назначает ей новый идентификатор."""
        self.id = Book._next_id
        Book._next_id += 1
        self.title = title
        self.author = author
        self.year = year
        self.genre = genre
        self.rating = rating
        self.available = available

    def to_dict(self):
        """Возвращает представление книги в виде словаря."""
        return {
            "id": self.id,
            "title": self.title,
            "author": self.author,
            "year": self.year,
            "genre": self.genre,
            "rating": self.rating,
            "available": self.available,
        }


# ==================== Схемы ====================

TitleStr = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
GenreStr = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


class ErrorDetail(BaseModel):
    """Описание одной детали ошибки, например ошибки валидации поля."""

    field: str = Field(description="Путь к полю или параметру запроса", examples=["body.rating"])
    message: str = Field(description="Описание ошибки", examples=["Input should be less than or equal to 5"])
    type: str = Field(description="Машиночитаемый тип ошибки", examples=["less_than_equal"])


class ErrorResponse(BaseModel):
    """Единый формат ответа API при ошибке."""

    code: str = Field(description="Машиночитаемый код ошибки", examples=["BOOK_NOT_FOUND"])
    message: str = Field(description="Человекочитаемое сообщение об ошибке", examples=["Книга не найдена"])
    details: Optional[list[ErrorDetail]] = Field(
        default=None,
        description="Дополнительные детали ошибки, например список ошибок валидации",
    )


class BookCreate(BaseModel):
    """Данные для создания новой книги."""

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "title": "Мастер и Маргарита",
                    "author": "Михаил Булгаков",
                    "year": 1966,
                    "genre": "роман",
                    "rating": 4.8,
                    "available": True,
                }
            ]
        }
    )

    title: TitleStr = Field(description="Название книги", examples=["Мастер и Маргарита"])
    author: TitleStr = Field(description="Автор книги", examples=["Михаил Булгаков"])
    year: int = Field(ge=1, le=2100, description="Год издания", examples=[1966])
    genre: GenreStr = Field(description="Жанр книги", examples=["роман"])
    rating: float = Field(ge=0, le=5, description="Рейтинг от 0 до 5", examples=[4.8])
    available: bool = Field(default=True, description="Доступна ли книга", examples=[True])


class BookUpdate(BaseModel):
    """Данные для частичного обновления книги. Передаются только изменяемые поля."""

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "rating": 5,
                    "available": False,
                }
            ]
        }
    )

    title: Optional[TitleStr] = Field(default=None, description="Название книги", examples=["Анна Каренина"])
    author: Optional[TitleStr] = Field(default=None, description="Автор книги", examples=["Лев Толстой"])
    year: Optional[int] = Field(default=None, ge=1, le=2100, description="Год издания", examples=[1878])
    genre: Optional[GenreStr] = Field(default=None, description="Жанр книги", examples=["роман"])
    rating: Optional[float] = Field(default=None, ge=0, le=5, description="Рейтинг от 0 до 5", examples=[4.6])
    available: Optional[bool] = Field(default=None, description="Доступна ли книга", examples=[True])


class BookOut(BaseModel):
    """Полное представление книги в ответах API."""

    model_config = ConfigDict(
        from_attributes=True,
        json_schema_extra={
            "examples": [
                {
                    "id": 1,
                    "title": "Мастер и Маргарита",
                    "author": "Михаил Булгаков",
                    "year": 1966,
                    "genre": "роман",
                    "rating": 4.8,
                    "available": True,
                }
            ]
        },
    )

    id: int = Field(description="Уникальный идентификатор книги", examples=[1])
    title: str = Field(description="Название книги", examples=["Мастер и Маргарита"])
    author: str = Field(description="Автор книги", examples=["Михаил Булгаков"])
    year: int = Field(description="Год издания", examples=[1966])
    genre: str = Field(description="Жанр книги", examples=["роман"])
    rating: float = Field(description="Рейтинг от 0 до 5", examples=[4.8])
    available: bool = Field(description="Доступна ли книга", examples=[True])


# ==================== Ошибки и обработчики ====================

class ApiError(Exception):
    """Исключение API с HTTP-статусом, кодом, сообщением и дополнительными деталями."""

    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        details: Optional[list[dict[str, str]]] = None,
        headers: Optional[dict[str, str]] = None,
    ):
        self.status_code = status_code
        self.code = code
        self.message = message
        self.details = details
        self.headers = headers
        super().__init__(message)


def build_error_content(code: str, message: str, details: Optional[list[dict[str, str]]] = None) -> dict[str, Any]:
    """Формирует тело ответа в едином формате ошибки."""
    content: dict[str, Any] = {"code": code, "message": message}
    if details:
        content["details"] = details
    return content


ERROR_CODES_BY_STATUS = {
    status.HTTP_400_BAD_REQUEST: "BAD_REQUEST",
    status.HTTP_401_UNAUTHORIZED: "UNAUTHORIZED",
    status.HTTP_403_FORBIDDEN: "FORBIDDEN",
    status.HTTP_404_NOT_FOUND: "NOT_FOUND",
    status.HTTP_405_METHOD_NOT_ALLOWED: "METHOD_NOT_ALLOWED",
    status.HTTP_409_CONFLICT: "CONFLICT",
    status.HTTP_415_UNSUPPORTED_MEDIA_TYPE: "UNSUPPORTED_MEDIA_TYPE",
    status.HTTP_422_UNPROCESSABLE_ENTITY: "VALIDATION_ERROR",
    status.HTTP_429_TOO_MANY_REQUESTS: "TOO_MANY_REQUESTS",
    status.HTTP_500_INTERNAL_SERVER_ERROR: "INTERNAL_SERVER_ERROR",
}

DEFAULT_ERROR_MESSAGES = {
    status.HTTP_400_BAD_REQUEST: "Некорректный запрос",
    status.HTTP_401_UNAUTHORIZED: "Требуется аутентификация",
    status.HTTP_403_FORBIDDEN: "Доступ запрещён",
    status.HTTP_404_NOT_FOUND: "Ресурс не найден",
    status.HTTP_405_METHOD_NOT_ALLOWED: "Метод не поддерживается",
    status.HTTP_409_CONFLICT: "Конфликт данных",
    status.HTTP_415_UNSUPPORTED_MEDIA_TYPE: "Неподдерживаемый тип данных",
    status.HTTP_422_UNPROCESSABLE_ENTITY: "Ошибка валидации запроса",
    status.HTTP_429_TOO_MANY_REQUESTS: "Слишком много запросов",
    status.HTTP_500_INTERNAL_SERVER_ERROR: "Внутренняя ошибка сервера",
}

BOOK_NOT_FOUND_RESPONSE = {
    404: {
        "model": ErrorResponse,
        "description": "Книга не найдена",
        "content": {
            "application/json": {
                "example": {"code": "BOOK_NOT_FOUND", "message": "Книга не найдена"}
            }
        },
    }
}

VALIDATION_ERROR_RESPONSE = {
    422: {
        "model": ErrorResponse,
        "description": "Ошибка валидации запроса",
        "content": {
            "application/json": {
                "example": {
                    "code": "VALIDATION_ERROR",
                    "message": "Ошибка валидации запроса",
                    "details": [
                        {
                            "field": "body.rating",
                            "message": "Input should be less than or equal to 5",
                            "type": "less_than_equal",
                        }
                    ],
                }
            }
        },
    }
}

INVALID_IDEMPOTENCY_KEY_RESPONSE = {
    400: {
        "model": ErrorResponse,
        "description": "Некорректный заголовок Idempotency-Key",
        "content": {
            "application/json": {
                "example": {
                    "code": "INVALID_IDEMPOTENCY_KEY",
                    "message": "Заголовок Idempotency-Key должен быть непустой строкой длиной до 255 символов",
                }
            }
        },
    }
}

IDEMPOTENCY_CONFLICT_RESPONSE = {
    409: {
        "model": ErrorResponse,
        "description": "Ключ идемпотентности уже использован с другим телом запроса",
        "content": {
            "application/json": {
                "example": {
                    "code": "IDEMPOTENCY_KEY_CONFLICT",
                    "message": "Ключ идемпотентности уже использован с другим телом запроса",
                }
            }
        },
    }
}

RATE_LIMIT_RESPONSE = {
    429: {
        "model": ErrorResponse,
        "description": "Превышен лимит запросов",
        "headers": {
            "Retry-After": {
                "description": "Количество секунд до сброса лимита",
                "schema": {"type": "integer"},
            }
        },
        "content": {
            "application/json": {
                "example": {
                    "code": "RATE_LIMIT_EXCEEDED",
                    "message": "Слишком много запросов. Попробуйте позже.",
                }
            }
        },
    }
}

INTERNAL_ERROR_RESPONSE = {
    500: {
        "model": ErrorResponse,
        "description": "Внутренняя ошибка сервера",
        "content": {
            "application/json": {
                "example": {
                    "code": "INTERNAL_SERVER_ERROR",
                    "message": "Внутренняя ошибка сервера",
                }
            }
        },
    }
}

BOOK_COLLECTION_RESPONSES = {
    **VALIDATION_ERROR_RESPONSE,
    **RATE_LIMIT_RESPONSE,
    **INTERNAL_ERROR_RESPONSE,
}

BOOK_ITEM_RESPONSES = {
    **BOOK_NOT_FOUND_RESPONSE,
    **VALIDATION_ERROR_RESPONSE,
    **RATE_LIMIT_RESPONSE,
    **INTERNAL_ERROR_RESPONSE,
}

BOOK_CREATE_RESPONSES = {
    **INVALID_IDEMPOTENCY_KEY_RESPONSE,
    **IDEMPOTENCY_CONFLICT_RESPONSE,
    **VALIDATION_ERROR_RESPONSE,
    **RATE_LIMIT_RESPONSE,
    **INTERNAL_ERROR_RESPONSE,
}


# ==================== Ограничение частоты запросов ====================

MAX_IDEMPOTENCY_KEY_LENGTH = 255
RATE_LIMIT_MAX_REQUESTS = 60
RATE_LIMIT_WINDOW_SECONDS = 60

_rate_limit_lock = threading.Lock()
_rate_limit_requests: dict[str, list[float]] = {}


def enforce_rate_limit(request: Request) -> None:
    """Ограничивает частоту запросов к /books: не более 60 запросов за 60 секунд с одного IP."""
    client_host = request.client.host if request.client else "unknown"
    now = time.monotonic()
    cutoff = now - RATE_LIMIT_WINDOW_SECONDS

    with _rate_limit_lock:
        timestamps = _rate_limit_requests.setdefault(client_host, [])
        while timestamps and timestamps[0] <= cutoff:
            timestamps.pop(0)

        if len(timestamps) >= RATE_LIMIT_MAX_REQUESTS:
            retry_after = max(1, int(RATE_LIMIT_WINDOW_SECONDS - (now - timestamps[0])) + 1)
            raise ApiError(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                code="RATE_LIMIT_EXCEEDED",
                message="Слишком много запросов. Попробуйте позже.",
                headers={"Retry-After": str(retry_after)},
            )

        timestamps.append(now)


# ==================== Данные ====================

books = [
    Book("Мастер и Маргарита", "Михаил Булгаков", 1966, "роман", 4.8, True),
    Book("Преступление и наказание", "Фёдор Достоевский", 1866, "роман", 4.7, True),
    Book("Евгений Онегин", "Александр Пушкин", 1833, "роман в стихах", 4.6, False),
    Book("Война и мир", "Лев Толстой", 1869, "роман-эпопея", 4.5, True),
    Book("Двенадцать стульев", "Илья Ильф, Евгений Петров", 1928, "сатира", 4.7, True),
    Book("Анна Каренина", "Лев Толстой", 1878, "роман", 4.6, True),
    Book("Тихий Дон", "Михаил Шолохов", 1940, "роман-эпопея", 4.8, False),
    Book("Сто лет одиночества", "Габриэль Гарсиа Маркес", 1967, "магический реализм", 4.9, True),
    Book("1984", "Джордж Оруэлл", 1949, "антиутопия", 4.7, True),
    Book("Над пропастью во ржи", "Джером Сэлинджер", 1951, "роман воспитания", 4.5, False),
]

idempotency_store: dict[str, dict[str, Any]] = {}
creation_lock = threading.Lock()
logger = logging.getLogger(__name__)


# ==================== API ====================

app = FastAPI(
    title="Books API",
    description=(
        "API для управления каталогом книг.\n\n"
        "Возможности:\n"
        "- CRUD-операции с книгами\n"
        "- фильтрация по автору, году, жанру и доступности\n"
        "- поиск по названию и автору\n"
        "- сортировка и пагинация\n"
        "- версионирование API: актуальные маршруты `/api/v1/books`, старые `/books` помечены как устаревшие\n"
        "- единый формат ошибок с кодом и сообщением\n"
        "- идемпотентное создание через заголовок `Idempotency-Key`\n"
        "- ограничение частоты запросов\n"
        "- health-check `/health`\n\n"
        "Swagger UI доступен по адресу `/docs`, ReDoc — по адресу `/redoc`."
    ),
    version="1.0.0",
    openapi_tags=[
        {
            "name": "Книги",
            "description": (
                "Операции с каталогом книг: чтение, создание, обновление и удаление. "
                "Актуальная версия — `/api/v1/books`; маршруты `/books` без префикса "
                "оставлены для обратной совместимости и помечены как устаревшие."
            ),
        },
        {
            "name": "Служебные",
            "description": "Служебные эндпоинты для проверки доступности и состояния API.",
        },
    ],
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url="/openapi.json",
)


@app.exception_handler(ApiError)
async def api_error_handler(request: Request, exc: ApiError) -> JSONResponse:
    """Преобразует ApiError в JSON-ответ единого формата."""
    return JSONResponse(
        status_code=exc.status_code,
        content=build_error_content(exc.code, exc.message, exc.details),
        headers=exc.headers,
    )


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    """Преобразует ошибки валидации Pydantic в единый формат ошибки."""
    details = []
    for error in exc.errors():
        location = ".".join(str(part) for part in error.get("loc", ()))
        details.append(
            {
                "field": location or "request",
                "message": error.get("msg", "Ошибка валидации"),
                "type": error.get("type", "validation_error"),
            }
        )

    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        content=build_error_content(
            "VALIDATION_ERROR",
            "Ошибка валидации запроса",
            details,
        ),
    )


@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    """Преобразует HTTP-исключения Starlette/FastAPI в единый формат ошибки."""
    code = ERROR_CODES_BY_STATUS.get(exc.status_code, "HTTP_ERROR")
    message = DEFAULT_ERROR_MESSAGES.get(exc.status_code, "Ошибка запроса")

    if isinstance(exc.detail, str) and exc.detail and exc.detail not in {"Not Found", "Method Not Allowed"}:
        message = exc.detail

    return JSONResponse(
        status_code=exc.status_code,
        content=build_error_content(code, message),
        headers=getattr(exc, "headers", None),
    )


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """Логирует непредвиденную ошибку и возвращает 500 в едином формате."""
    logger.exception("Необработанная ошибка при обработке %s %s", request.method, request.url.path)
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content=build_error_content("INTERNAL_SERVER_ERROR", "Внутренняя ошибка сервера"),
    )


books_router = APIRouter()


@app.get("/", tags=["Служебные"], summary="Проверка сервиса", response_description="Имя сервиса")
def root():
    """Проверяет доступность API и возвращает имя сервиса."""
    return {"host": "Books"}


@app.get("/health", tags=["Служебные"], summary="Проверка состояния сервиса", response_description="Состояние сервиса")
def health():
    """Возвращает статус готовности сервиса и количество книг в памяти."""
    return {"status": "ok", "books_count": len(books)}


@books_router.get(
    "/books",
    response_model=list[BookOut],
    tags=["Книги"],
    summary="Получить список книг",
    response_description="Список книг после применения фильтров, сортировки и пагинации",
    dependencies=[Depends(enforce_rate_limit)],
    responses=BOOK_COLLECTION_RESPONSES,
)
def get_books(
    author: Optional[str] = Query(
        default=None, description="Точное имя автора без учёта регистра", examples=["Лев Толстой"]
    ),
    year: Optional[int] = Query(default=None, ge=1, le=2100, description="Год издания", examples=[1878]),
    genre: Optional[str] = Query(default=None, description="Жанр без учёта регистра", examples=["роман"]),
    available: Optional[bool] = Query(default=None, description="Фильтр по доступности книги", examples=[True]),
    search: Optional[str] = Query(
        default=None, description="Поиск по части названия или имени автора", examples=["Толстой"]
    ),
    sort_by: Literal["id", "title", "author", "year", "rating"] = Query(
        default="id", description="Поле сортировки", examples=["rating"]
    ),
    order: Literal["asc", "desc"] = Query(default="asc", description="Направление сортировки", examples=["desc"]),
    skip: int = Query(default=0, ge=0, description="Количество пропускаемых записей", examples=[0]),
    limit: int = Query(
        default=100, ge=1, le=100, description="Максимальное количество записей в ответе", examples=[10]
    ),
):
    """Возвращает список книг с фильтрацией, поиском, сортировкой и пагинацией.

    Все параметры необязательны и могут комбинироваться. По умолчанию книги
    отсортированы по `id` по возрастанию, а в ответ попадает до 100 записей.
    """
    result = books

    if author:
        result = [book for book in result if book.author.casefold() == author.casefold()]

    if year is not None:
        result = [book for book in result if book.year == year]

    if genre:
        result = [book for book in result if book.genre.casefold() == genre.casefold()]

    if available is not None:
        result = [book for book in result if book.available == available]

    if search:
        query = search.casefold()
        result = [
            book
            for book in result
            if query in book.title.casefold() or query in book.author.casefold()
        ]

    reverse = order == "desc"
    result = sorted(
        result,
        key=lambda book: (
            getattr(book, sort_by).casefold()
            if isinstance(getattr(book, sort_by), str)
            else getattr(book, sort_by)
        ),
        reverse=reverse,
    )

    return result[skip: skip + limit]


def find_book(book_id: int) -> Book:
    """Находит книгу по идентификатору или выбрасывает ApiError с кодом 404."""
    for book in books:
        if book.id == book_id:
            return book
    raise ApiError(
        status_code=status.HTTP_404_NOT_FOUND,
        code="BOOK_NOT_FOUND",
        message="Книга не найдена",
    )


@books_router.get(
    "/books/{book_id}",
    response_model=BookOut,
    tags=["Книги"],
    summary="Получить книгу по id",
    response_description="Найденная книга",
    dependencies=[Depends(enforce_rate_limit)],
    responses=BOOK_ITEM_RESPONSES,
)
def get_book(book_id: Annotated[int, Path(description="Идентификатор книги", examples=[1])]):
    """Возвращает книгу по её идентификатору."""
    return find_book(book_id)


@books_router.post(
    "/books",
    response_model=BookOut,
    status_code=status.HTTP_201_CREATED,
    tags=["Книги"],
    summary="Создать книгу",
    response_description="Созданная книга с автоматически назначенным id",
    dependencies=[Depends(enforce_rate_limit)],
    responses=BOOK_CREATE_RESPONSES,
)
def add_book(
    book: BookCreate,
    idempotency_key: Optional[str] = Header(
        default=None,
        alias="Idempotency-Key",
        description=(
            "Ключ идемпотентности длиной до 255 символов. Повторный POST с тем же ключом "
            "и тем же телом вернёт ранее созданную книгу без создания дубликата."
        ),
        examples=["create-book-1001"],
    ),
):
    """Создаёт новую книгу с автоматической генерацией id и возвращает её.

    При наличии заголовка `Idempotency-Key` результат сохраняется в памяти.
    Повторный запрос с тем же ключом и телом возвращает сохранённый ответ.
    Тот же ключ с другим телом приводит к ошибке `409 Conflict`.
    """
    key = None
    request_hash = None

    if idempotency_key is not None:
        key = idempotency_key.strip()
        if not key or len(key) > MAX_IDEMPOTENCY_KEY_LENGTH:
            raise ApiError(
                status_code=status.HTTP_400_BAD_REQUEST,
                code="INVALID_IDEMPOTENCY_KEY",
                message="Заголовок Idempotency-Key должен быть непустой строкой длиной до 255 символов",
            )

        payload = json.dumps(
            book.model_dump(),
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        request_hash = hashlib.sha256(payload.encode("utf-8")).hexdigest()

    with creation_lock:
        if key is not None and request_hash is not None:
            stored = idempotency_store.get(key)
            if stored is not None:
                if stored["request_hash"] != request_hash:
                    raise ApiError(
                        status_code=status.HTTP_409_CONFLICT,
                        code="IDEMPOTENCY_KEY_CONFLICT",
                        message="Ключ идемпотентности уже использован с другим телом запроса",
                    )
                return stored["response"]

        new_book = Book(
            title=book.title,
            author=book.author,
            year=book.year,
            genre=book.genre,
            rating=book.rating,
            available=book.available,
        )
        books.append(new_book)
        response_data = new_book.to_dict()

        if key is not None and request_hash is not None:
            idempotency_store[key] = {
                "request_hash": request_hash,
                "response": response_data,
            }

        return response_data


@books_router.put(
    "/books/{book_id}",
    response_model=BookOut,
    tags=["Книги"],
    summary="Полностью заменить книгу",
    response_description="Обновлённая книга",
    dependencies=[Depends(enforce_rate_limit)],
    responses=BOOK_ITEM_RESPONSES,
)
def replace_book(
    book_id: Annotated[int, Path(description="Идентификатор книги", examples=[1])],
    book: BookCreate,
):
    """Полностью заменяет данные книги с указанным идентификатором."""
    existing = find_book(book_id)
    existing.title = book.title
    existing.author = book.author
    existing.year = book.year
    existing.genre = book.genre
    existing.rating = book.rating
    existing.available = book.available
    return existing


@books_router.patch(
    "/books/{book_id}",
    response_model=BookOut,
    tags=["Книги"],
    summary="Частично обновить книгу",
    response_description="Обновлённая книга",
    dependencies=[Depends(enforce_rate_limit)],
    responses=BOOK_ITEM_RESPONSES,
)
def update_book(
    book_id: Annotated[int, Path(description="Идентификатор книги", examples=[1])],
    book: BookUpdate,
):
    """Частично обновляет книгу: изменяются только переданные поля."""
    existing = find_book(book_id)
    data = book.model_dump(exclude_unset=True)

    for field, value in data.items():
        if value is not None:
            setattr(existing, field, value)

    return existing


@books_router.delete(
    "/books/{book_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    tags=["Книги"],
    summary="Удалить книгу",
    response_description="Книга удалена",
    dependencies=[Depends(enforce_rate_limit)],
    responses=BOOK_ITEM_RESPONSES,
)
def delete_book(book_id: Annotated[int, Path(description="Идентификатор книги", examples=[1])]):
    """Удаляет книгу по идентификатору и возвращает пустой ответ с кодом 204."""
    existing = find_book(book_id)
    books.remove(existing)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


app.include_router(books_router, prefix="/api/v1")
app.include_router(books_router, deprecated=True)
