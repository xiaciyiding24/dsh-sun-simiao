import { readFile } from "node:fs/promises";
import { fileURLToPath } from "node:url";
import { BUNDLED_SKILL_RANK } from "@deepseek-ai/dsh-skill";

export const name = "sun-simiao";
export const inject = ["skills"];

const PROVIDER_NAME = "dsh-sun-simiao";
const INVOCATION = { modelInvocable: true, userInvocable: true };

const DEFINITIONS = [
  {
    name: "sun-simiao",
    description: "孙思邈 · 中西医结合医助：对话式结构化问诊（主诉→OLD CARTS 现病史→十问歌全身采集→舌象引导，每轮≤3 问），问诊完整度计分卡与 30 组病症确认核对表；检查报告/舌象/皮损三档解读；按中医药大学统编教材做辨病 + 辨证 + 西医鉴别三重分析，输出证型推理链、方案交付卡、中西药相互作用核查与复诊疗效追踪；知识库三平台维护（Obsidian/Dify/ima），stdio MCP Server 17 个结构化工具；三道用药安全闸（主诉红线初筛含否定语境识别、十八反十九畏核查、妊娠禁忌核查），急诊红线命中即终止线上调理引导 120。所有内容仅为教材知识参考，不构成诊断或处方。当用户提到问诊、十问歌、辨证、证型、舌象、看检查报告、血常规、中药、方剂、十八反十九畏、妊娠禁忌、中西药相互作用、体质、针灸穴位、食疗、复诊、孙思邈、中医调理时使用。",
  },
];

const CANDIDATES = DEFINITIONS.map((definition) => {
  const url = new URL(`./skills/${definition.name}/SKILL.md`, import.meta.url);
  return {
    ...definition,
    invocation: INVOCATION,
    provider: PROVIDER_NAME,
    source: "bundled",
    resourceBase: {
      kind: "directory",
      path: fileURLToPath(new URL(`./skills/${definition.name}/`, import.meta.url)),
    },
    rank: BUNDLED_SKILL_RANK,
    locator: url,
  };
});

const provider = {
  name: PROVIDER_NAME,
  list: () => Promise.resolve(CANDIDATES),
  async get(candidate) {
    if (!(candidate.locator instanceof URL)) {
      throw new Error("sun-simiao skill locator must be a URL");
    }
    return {
      name: candidate.name,
      description: candidate.description,
      invocation: candidate.invocation,
      provider: candidate.provider,
      source: candidate.source,
      ...(candidate.resourceBase === undefined ? {} : { resourceBase: candidate.resourceBase }),
      content: stripFrontmatter(await readFile(candidate.locator, "utf8")),
    };
  },
};

export function apply(ctx) {
  ctx.skills.registerProvider(() => provider);
}

function stripFrontmatter(value) {
  if (!value.startsWith("---\n")) return value;
  const end = value.indexOf("\n---\n", 4);
  return end === -1 ? value : value.slice(end + 5);
}
