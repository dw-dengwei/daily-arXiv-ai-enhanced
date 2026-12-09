from typing import List
from pydantic import BaseModel, Field, field_validator
from runtime import build_topics_field_description, normalize_llm_topics


class Structure(BaseModel):
    tldr: str = Field(description="generate a too long; didn't read summary")
    motivation: str = Field(description="describe the motivation in this paper")
    method: str = Field(description="method of this paper")
    result: str = Field(description="result of this paper")
    conclusion: str = Field(description="conclusion of this paper")
    topics: List[str] = Field(
        default_factory=list,
        description=build_topics_field_description(),
    )

    @field_validator("topics", mode="before")
    @classmethod
    def _validate_topics(cls, value):
        return normalize_llm_topics(value)