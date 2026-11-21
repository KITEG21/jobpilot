"""Ready-made configs for public job feeds. Each board's own terms apply: they ask for links back and
low volume, and JobPilot only stores the posting URL, title and company for personal use."""

PRESETS = [
    {
        "slug": "remotive",
        "name": "Remotive",
        "kind": "json",
        "notes": "Empleos remotos. Su API pide enlazar de vuelta a Remotive.",
        "config": {
            "url": "https://remotive.com/api/remote-jobs?search={query}&limit=50",
            "items": "jobs",
            "fields": {"title": "title", "company": "company_name", "url": "url",
                       "location": "candidate_required_location", "posted_date": "publication_date"},
        },
    },
    {
        "slug": "remoteok",
        "name": "Remote OK",
        "kind": "json",
        "notes": "Empleos remotos. Un único feed, filtrado por tus queries.",
        "config": {
            "url": "https://remoteok.com/api",
            "items": "",
            "skip_first": 1,
            "fields": {"title": "position", "company": "company", "url": "url", "location": "location",
                       "posted_date": "date", "description": "description"},
        },
    },
    {
        "slug": "himalayas",
        "name": "Himalayas",
        "kind": "json",
        "notes": "Empleos remotos que indican qué países y husos horarios aceptan. Últimos 100, filtrados por tus queries.",
        "config": {
            "url": "https://himalayas.app/jobs/api?limit=100",
            "items": "jobs",
            "fields": {"title": "title", "company": "companyName", "url": "applicationLink",
                       "location": "locationRestrictions", "posted_date": "pubDate", "description": "excerpt"},
        },
    },
    {
        "slug": "arbeitnow",
        "name": "Arbeitnow",
        "kind": "json",
        "notes": "Empleos en Europa y remotos, sobre todo en Alemania. Última página, filtrada por tus queries.",
        "config": {
            "url": "https://www.arbeitnow.com/api/job-board-api",
            "items": "data",
            "fields": {"title": "title", "company": "company_name", "url": "url", "location": "location",
                       "posted_date": "created_at", "remote": "remote"},
        },
    },
    {
        "slug": "wwr-backend",
        "name": "We Work Remotely: Back-End",
        "kind": "rss",
        "notes": "Feed RSS de la categoría back-end. Los títulos tienen la forma «Empresa: Puesto».",
        "config": {
            "url": "https://weworkremotely.com/categories/remote-back-end-programming-jobs.rss",
            "fields": {"title": "title", "url": "link", "location": "region", "posted_date": "pubDate",
                       "description": "description"},
            "title_regex": r"^(?P<company>[^:]+):\s*(?P<title>.+)$",
        },
    },
    {
        "slug": "wwr-fullstack",
        "name": "We Work Remotely: Full-Stack",
        "kind": "rss",
        "notes": "Feed RSS de la categoría full-stack.",
        "config": {
            "url": "https://weworkremotely.com/categories/remote-full-stack-programming-jobs.rss",
            "fields": {"title": "title", "url": "link", "location": "region", "posted_date": "pubDate",
                       "description": "description"},
            "title_regex": r"^(?P<company>[^:]+):\s*(?P<title>.+)$",
        },
    },
]
