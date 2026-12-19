from typing import Annotated, Literal, Optional

from fastapi import FastAPI, HTTPException, Path, Query, Response, status
from pydantic import BaseModel, ConfigDict, Field, StringConstraints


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


class ErrorResponse(BaseModel):
    """Стандартный ответ API при ошибке."""

    detail: str = Field(description="Текст ошибки", examples=["Книга не найдена"])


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


BOOK_NOT_FOUND_RESPONSE = {
    404: {
        "model": ErrorResponse,
        "description": "Книга не найдена",
        "content": {
            "application/json": {
                "example": {"detail": "Книга не найдена"}
            }
        },
    }
}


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


# ==================== API ====================

app = FastAPI(
    title="Books API",
    description=(
        "API для управления каталогом книг.\n\n"
        "Возможности:\n"
        "- CRUD-операции с книгами\n"
        "- фильтрация по автору, году, жанру и доступности\n"
        "- поиск по названию и автору\n"
        "- сортировка и пагинация\n\n"
        "Swagger UI доступен по адресу `/docs`, ReDoc — по адресу `/redoc`."
    ),
    version="1.0.0",
    openapi_tags=[
        {
            "name": "Книги",
            "description": "Операции с каталогом книг: чтение, создание, обновление и удаление.",
        },
        {
            "name": "Служебные",
            "description": "Служебные эндпоинты для проверки доступности API.",
        },
    ],
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url="/openapi.json",
)


@app.get("/", tags=["Служебные"], summary="Проверка сервиса", response_description="Имя сервиса")
def root():
    """Проверяет доступность API и возвращает имя сервиса."""
    return {"host": "Books"}


@app.get(
    "/books",
    response_model=list[BookOut],
    tags=["Книги"],
    summary="Получить список книг",
    response_description="Список книг после применения фильтров, сортировки и пагинации",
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
    """Находит книгу по идентификатору или выбрасывает HTTP 404."""
    for book in books:
        if book.id == book_id:
            return book
    raise HTTPException(status_code=404, detail="Книга не найдена")


@app.get(
    "/books/{book_id}",
    response_model=BookOut,
    tags=["Книги"],
    summary="Получить книгу по id",
    response_description="Найденная книга",
    responses=BOOK_NOT_FOUND_RESPONSE,
)
def get_book(book_id: Annotated[int, Path(description="Идентификатор книги", examples=[1])]):
    """Возвращает книгу по её идентификатору."""
    return find_book(book_id)


@app.post(
    "/books",
    response_model=BookOut,
    status_code=status.HTTP_201_CREATED,
    tags=["Книги"],
    summary="Создать книгу",
    response_description="Созданная книга с автоматически назначенным id",
)
def add_book(book: BookCreate):
    """Создаёт новую книгу с автоматической генерацией id и возвращает её."""
    new_book = Book(
        title=book.title,
        author=book.author,
        year=book.year,
        genre=book.genre,
        rating=book.rating,
        available=book.available,
    )

    books.append(new_book)
    return new_book


@app.put(
    "/books/{book_id}",
    response_model=BookOut,
    tags=["Книги"],
    summary="Полностью заменить книгу",
    response_description="Обновлённая книга",
    responses=BOOK_NOT_FOUND_RESPONSE,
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


@app.patch(
    "/books/{book_id}",
    response_model=BookOut,
    tags=["Книги"],
    summary="Частично обновить книгу",
    response_description="Обновлённая книга",
    responses=BOOK_NOT_FOUND_RESPONSE,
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


@app.delete(
    "/books/{book_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    tags=["Книги"],
    summary="Удалить книгу",
    response_description="Книга удалена",
    responses=BOOK_NOT_FOUND_RESPONSE,
)
def delete_book(book_id: Annotated[int, Path(description="Идентификатор книги", examples=[1])]):
    """Удаляет книгу по идентификатору и возвращает пустой ответ с кодом 204."""
    existing = find_book(book_id)
    books.remove(existing)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
