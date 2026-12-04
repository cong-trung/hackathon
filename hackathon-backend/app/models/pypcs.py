"""Request models for the PYPCS dynamic questionnaire/matrix subsystem."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class PYPCSVisibleQuestionsRequest(BaseModel):
    selected_modules: list[str] = Field(default_factory=list)
    role: str | None = None


class PYPCSMatrixCellPayload(BaseModel):
    question_id: str = Field(..., min_length=1)
    module_key: str = Field(..., min_length=1)
    answer: str = ""


class PYPCSMatrixSubmissionRequest(BaseModel):
    selected_modules: list[str] = Field(default_factory=list)
    role: str | None = None
    submitted_by: str | None = None
    product_name: str | None = None
    prodgroup3: str | None = None
    operation: str | None = None
    cells: list[PYPCSMatrixCellPayload] = Field(default_factory=list)
    # If set, updates the existing submission in place instead of creating a new one.
    submission_id: str | None = None
    status: Literal["draft", "waiting_me", "final"] = "draft"
    expected_version: str | None = None
    edit_reason: str | None = None
    # Mandatory mail review: before a final save sends the notification the submitter must
    # approve the composed mail, optionally editing the To/Cc lists. A final save without
    # mail_reviewed is rejected, so no mail can leave unreviewed.
    mail_reviewed: bool = False
    # Reviewed recipient lists. When omitted (or for drafts) the mail keeps the lists derived
    # from the PdO owner / product group cells. Admin copies stay fixed on Bcc either way.
    mail_to: list[str] | None = None
    mail_cc: list[str] | None = None


class PYPCSMeReviewRequest(BaseModel):
    """Mark (or reopen) the ME review of owned modules on a waiting_me ticket.

    `modules` defaults to every module the caller may review.
    """

    reviewed: bool = True
    modules: list[str] | None = None


class PYPCSMatrixMailPreviewRequest(BaseModel):
    """Compose the final-submission mail for review without saving or sending anything."""

    selected_modules: list[str] = Field(default_factory=list)
    cells: list[PYPCSMatrixCellPayload] = Field(default_factory=list)
    submission_id: str | None = None
    product_name: str | None = None
    prodgroup3: str | None = None


class PYPCSQuestionDescriptionUpdate(BaseModel):
    description: str = ""


class PYPCSActionItemRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: str | None = None
    event_id: str = Field(default="")
    module: list[str] = Field(default_factory=list, max_length=100)
    ar_follow_up: str = Field(default="", max_length=5000)
    actionable_item: str = Field(default="", max_length=5000)
    reference: str = Field(default="", max_length=5000)
    description: str = Field(default="", max_length=5000)
    package: list[str] = Field(default_factory=list, max_length=100)
    bare_die_lid: list[str] = Field(default_factory=list, max_length=100)
    foveros: list[str] = Field(default_factory=list, max_length=100)
    segment: list[str] = Field(default_factory=list, max_length=100)
    xvi_tool_type: list[str] = Field(default_factory=list, max_length=100)
    xvi_tool_comment: str = Field(default="", max_length=5000)
    lts_ball: list[str] = Field(default_factory=list, max_length=100)
    hdmx_ap_pan: list[str] = Field(default_factory=list, max_length=100)
    update_by: str = Field(default="", max_length=5000)
    scenario: str = Field(default="", max_length=5000)

    @field_validator(
        "ar_follow_up",
        "event_id",
        "actionable_item",
        "reference",
        "description",
        "xvi_tool_comment",
        "update_by",
        "scenario",
        mode="before",
    )
    @classmethod
    def trim_text(cls, value):
        return value.strip() if isinstance(value, str) else value

    @field_validator(
        "module",
        "package",
        "bare_die_lid",
        "foveros",
        "segment",
        "xvi_tool_type",
        "lts_ball",
        "hdmx_ap_pan",
        mode="before",
    )
    @classmethod
    def trim_applicability_values(cls, values):
        if isinstance(values, list):
            return [value.strip() if isinstance(value, str) else value for value in values]
        return values


class ProductActionMatrixCellUpdate(BaseModel):
    action_nbr: int
    status: str = ""
    comment: str = ""


class ProductActionMatrixRowUpdate(BaseModel):
    product_key: str = ""
    module_group: str = ""
    updated_by: str = ""
    cells: list[ProductActionMatrixCellUpdate] = Field(default_factory=list)
