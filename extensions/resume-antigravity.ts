import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";
import { registerResumeCommand } from "./resume-session.ts";

export default function (pi: ExtensionAPI) {
	registerResumeCommand(pi, {
		tool: "antigravity",
		command: "resume-antigravity",
		product: "Antigravity",
	});
}
