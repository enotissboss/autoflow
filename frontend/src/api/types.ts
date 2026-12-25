import type { components } from "./schema";

type S = components["schemas"];

export type ApiErrorBody = S["Error"];
export type FieldError = S["FieldError"];

export type User = S["User"];
export type UserStatus = S["UserStatus"];
export type UserRole = S["UserRole"];
export type TelegramLoginStart = S["TelegramLoginStart"];
export type TelegramLoginPoll = S["TelegramLoginPoll"];

export type AdminUser = S["AdminUser"];
export type AdminUserPage = S["AdminUserPage"];
export type ArchivedSchema = S["ArchivedSchema"];
export type ArchivedSchemaDetail = S["ArchivedSchemaDetail"];

export type BlockDefinition = S["BlockDefinition"];
export type BlockCategory = S["BlockCategory"];
export type BlockPort = S["BlockPort"];

export type Graph = S["Graph"];
export type GraphNode = S["Node"];
export type GraphEdge = S["Edge"];

export type AutomationStatus = S["AutomationStatus"];
export type AutomationSummary = S["AutomationSummary"];
export type RecentAutomation = S["RecentAutomation"];
export type Automation = S["Automation"];
export type AutomationPage = S["AutomationPage"];
export type AutomationCreate = S["AutomationCreate"];
export type AutomationUpdate = S["AutomationUpdate"];
export type Draft = S["Draft"];
export type DraftUpdate = S["DraftUpdate"];
export type AutomationVersion = S["AutomationVersion"];
export type AutomationVersionDetail = S["AutomationVersionDetail"];
export type TestRunRequest = S["TestRunRequest"];

export type ExecutionStatus = S["ExecutionStatus"];
export type StepStatus = S["StepStatus"];
export type ExecutionSummary = S["ExecutionSummary"];
export type ExecutionDetail = S["ExecutionDetail"];
export type ExecutionStep = S["ExecutionStep"];
export type ExecutionPage = S["ExecutionPage"];

export type CredentialType = S["CredentialType"];
export type CredentialInfo = S["CredentialInfo"];
export type CredentialUsage = S["CredentialUsage"];
export type Credential = S["Credential"];
export type CredentialCreate = S["CredentialCreate"];
export type CredentialTestResult = S["CredentialTestResult"];
export type TelegramAccountStart = S["TelegramAccountStart"];
export type TelegramAccountStep = S["TelegramAccountStep"];

export type AiSpending = S["AiSpending"];
export type AiModel = S["AiModel"];
export type AssistantMessage = S["AssistantMessage"];
export type Dashboard = S["Dashboard"];
export type TemplateLink = S["TemplateLink"];
export type TemplatePreview = S["TemplatePreview"];
export type AssistantProposal = S["AssistantProposal"];

export type GroupRole = S["GroupRole"];
export type Group = S["Group"];
export type GroupDetail = S["GroupDetail"];
export type GroupMember = S["GroupMember"];
export type GroupUpdate = S["GroupUpdate"];
export type GroupInvite = S["GroupInvite"];
export type GroupInviteCreate = S["GroupInviteCreate"];
