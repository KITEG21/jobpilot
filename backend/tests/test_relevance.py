"""How a posting's title fits a search profile: its stack first, then its role. Off postings are skipped."""

import pytest

from app.features.search_profiles import relevance as R
from app.features.search_profiles.models import SearchProfile

DOTNET = SearchProfile(name=".Net", queries=[".Net developer", "Desenvolvedor .Net", "Desenvolvedor de Software", "Backend Engineer"],
                       title_keywords=[".Net", "Backend", "Rest APIs", "Senior", "Pleno"], exclude_keywords=[])


@pytest.mark.parametrize("title, level", [
    # Good: the profile's stack, any of its names
    ("Senior .NET Developer", "high"),
    ("Desenvolvedor C# Pleno", "high"),
    ("ASP.NET Engineer / R + D", "high"),
    ("Full-Stack Software Engineer (C#, .Net, React)", "high"),
    ("Desenvolvedor Backend .Net/C++/C#", "high"),
    ("Tech Lead .NET", "high"),
    ("Integration Engineer - Rest APIs", "high"),
    # Moderate: a targeted role with no stack in the title
    ("Software Engineer II", "medium"),
    ("Senior Back-End Developer", "medium"),
    ("Full Stack Developer", "medium"),
    ("Desenvolvedor", "medium"),
    # Off: another stack, even with a targeted role or keyword
    ("Backend Developer (Ruby on Rails & GraphQL)", "low"),
    ("Desenvolvedor Backend Pleno - Java", "low"),
    ("Senior Software Engineer, Python Backend", "low"),
    ("Backend Engineer (Go), Workflow Engine", "low"),
    ("Middle Backend Engineer PHP/Laravel", "low"),
    ("Senior Backend Engineer – TypeScript & AI", "low"),
    # Off: a different job, even in the stack
    ("QA Engineer (.NET)", "low"),
    ("Engineering Manager .NET", "low"),
    ("Data Engineer", "low"),
    ("Sales Development Representative", "low"),
    # Off: nothing the profile asks for
    ("Network Engineer – Data Center", "low"),
    ("Go-to-market Specialist", "low"),
])
def test_title_fit(title, level):
    assert R.classify(title, R.target(DOTNET)).level == level


def test_seniority_is_never_a_good_fit_by_itself():
    assert R.target(DOTNET).keywords == ["Rest APIs"]
    assert R.classify("Senior Product Manager", R.target(DOTNET)).level == "low"


def test_the_description_settles_a_moderate_title():
    target = R.target(DOTNET)
    assert R.classify("Software Engineer II", target, "We build APIs in C# and ASP.NET Core").level == "high"
    assert R.classify("Software Engineer II", target, "Stack: Java 17, Spring Boot, Kafka").level == "low"
    assert R.classify("Software Engineer II", target, "Great team, flexible hours").level == "medium"


def test_a_role_profile_without_a_stack():
    data = SearchProfile(name="Data", queries=["Data Engineer", "Engenheiro de Dados"], title_keywords=["Spark"], exclude_keywords=[])
    target = R.target(data)
    assert R.classify("Senior Data Engineer", target).level == "medium"
    assert R.classify("Data Engineer (Spark)", target).level == "high"
    assert R.classify("Java Developer", target).level == "low"
