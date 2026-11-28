import type { AgentMoney } from "../api/contracts";

export const number = (value: number | null | undefined) =>
  value == null ? "—" : value.toLocaleString();
export const money = (value: AgentMoney | undefined) =>
  value == null ? "Not reported" : `$${value}`;
export const title = (value: string) =>
  value.replaceAll("_", " ").replace(/^./, (letter) => letter.toUpperCase());
export const date = (value: string | number) =>
  new Date(value).toLocaleString();
export const shortDate = (value: string) =>
  new Date(value).toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  });
export const time = (value: string | number) =>
  new Date(value).toLocaleTimeString(undefined, {
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hour12: false,
  });
export const modelLabel = (model: string) =>
  model.replace(/^gpt-(.+)-sol$/, "GPT-$1 Sol");
export const percent = (value: number | null) =>
  value === null ? "Not reported" : `${number(value)}%`;
