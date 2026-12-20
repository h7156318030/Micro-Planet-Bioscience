import { core } from "./zh/core";
import { library } from "./zh/library";
import { settings } from "./zh/settings";
import { tools } from "./zh/tools";

/**
 * Chinese translations, keyed by the English source string.
 * Split by domain into ./zh/{core,library,settings,tools}.ts (merged here).
 */
export const zh: Record<string, string> = {
  ...core,
  ...library,
  ...settings,
  ...tools,
};
