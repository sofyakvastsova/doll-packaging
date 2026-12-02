workspace "Doll Packaging" "Фактическая архитектура локального прототипа" {
    !impliedRelationships false
    model {
        maker = person "Мастер-кукольник" "Создаёт упаковку для куклы по фотографии."
        customer = person "Заказчик подарка" "Оформляет персонализированную упаковку для подарка."
        packaging = softwareSystem "Doll Packaging" "Создаёт проект, изображение куклы и макет упаковки в PDF." {
            web = container "Веб-интерфейс" "Редактор, предпросмотр SVG и опрос статуса." "React 19, Vite, браузер" "Browser"
            api = container "API" "Гостевые проекты, файлы, очередь и экспорт PDF." "Python 3.12, FastAPI, Uvicorn, CairoSVG"
            worker = container "Worker генерации" "Получает задачи, вызывает AI и удаляет фон." "Python, asyncio, rembg"
            db = container "База проектов и очереди" "Проекты, параметры, assets и статусы задач." "SQLite" "Database"
            files = container "Файловое хранилище" "Сохраняет фотографии, результаты и PDF." "Локальная файловая система" "Database"
        }
        photopanda = softwareSystem "PhotoPanda API" "Внешняя генерация стилизованного изображения." "External"
        maker -> packaging "Создаёт персонализированную упаковку"
        customer -> packaging "Создаёт упаковку для подарка"
        packaging -> photopanda "Запрашивает изображение по фото"
        maker -> web "Загружает фото и оформляет упаковку" "HTTP / браузер"
        customer -> web "Загружает фото и скачивает PDF" "HTTP / браузер"
        web -> api "Загружает фото, ставит задачу, опрашивает статус и скачивает PDF" "HTTP / JSON, multipart, PDF"
        api -> db "Читает и сохраняет проекты и задачи" "SQLite / SQL"
        api -> files "Читает и записывает изображения и PDF" "Локальная файловая система"
        worker -> db "Атомарно получает задачи и записывает статус" "SQLite / SQL"
        worker -> files "Читает фото и сохраняет результаты" "Локальная файловая система"
        worker -> photopanda "Генерирует изображение по фото и референсам" "HTTPS / multipart"
    }
    views {
        systemContext packaging "1-context" {
            title "C4 Context — Doll Packaging"
            include *
            autoLayout lr
        }
        container packaging "2-container" {
            title "C4 Container — Doll Packaging"
            include *
            autoLayout lr
        }
        styles {
            element "Person" {
                shape Person
                background #29405A
                color #FFFFFF
            }
            element "Software System" {
                background #315C77
                color #FFFFFF
            }
            element "External" {
                background #666666
                color #FFFFFF
            }
            element "Container" {
                background #34766C
                color #FFFFFF
            }
            element "Database" {
                shape Cylinder
            }
            element "Browser" {
                shape WebBrowser
            }
        }
    }
}