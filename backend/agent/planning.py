"""11항목 기획서에서 목적·조사 이유·아이디어 비교·효과를 가설로 구조화한다."""
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator


class SourceReview(BaseModel):
    model_config=ConfigDict(extra='forbid',str_strip_whitespace=True)
    source_id: str = Field(min_length=1,max_length=180)
    selection_reason_hypothesis: str = Field(min_length=1,max_length=180)
    limitation: str = Field(min_length=1,max_length=180)


class IdeaComparison(BaseModel):
    model_config=ConfigDict(extra='forbid',str_strip_whitespace=True)
    idea_id: Literal['I01','I02','I03']
    value_proposal: str = Field(min_length=1,max_length=160)
    tradeoff: str = Field(min_length=1,max_length=160)
    verification_question: str = Field(min_length=1,max_length=160)


class ExpectedEffect(BaseModel):
    model_config=ConfigDict(extra='forbid',str_strip_whitespace=True)
    effect_hypothesis: str = Field(min_length=1,max_length=180)
    verification_method: str = Field(min_length=1,max_length=180)


class PlanningDetails(BaseModel):
    model_config=ConfigDict(extra='forbid',str_strip_whitespace=True)
    purpose_proposal: str = Field(min_length=1,max_length=200)
    goals: list[str] = Field(min_length=1,max_length=3)
    source_reviews: list[SourceReview] = Field(min_length=1,max_length=5)
    idea_comparisons: list[IdeaComparison] = Field(min_length=3,max_length=3)
    expected_effects: list[ExpectedEffect] = Field(min_length=1,max_length=3)

    @model_validator(mode='after')
    def valid_ids(self):
        if {item.idea_id for item in self.idea_comparisons}!={'I01','I02','I03'}:
            raise ValueError('아이디어 비교는 고유 ID 세 개가 필요합니다.')
        ids=[item.source_id for item in self.source_reviews]
        if len(set(ids))!=len(ids) or any(not goal.strip() or len(goal)>180 for goal in self.goals):
            raise ValueError('고유 출처와 1~180자의 목표를 작성하세요.')
        return self
