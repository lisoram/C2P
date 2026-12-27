/**
 * The questions on the landing page. Every answer says what the app does today; when a module
 * changes, check them again: 2 file_types.py and MAX_UPLOAD_MB, 3 drawing_assistant/prompt.md,
 * 4 to 8 docs/modules/C2P-Module-4-Process-Plan-Spec.md, 9 "Data per user" in docs/HANDOVER.md.
 */
export const QUESTIONS: { question: string; answer: string }[] = [
  {
    question: "What does Rocetri do?",
    answer: "It turns an engineering drawing into a machining process plan: the steps, their order, and the tool for each one. You check the data and approve the plan.",
  },
  {
    question: "Which files can I upload?",
    answer: "PDF, PNG, JPEG, DXF, DWG, DWT and STEP files, up to 25 MB each.",
  },
  {
    question: "Does the AI change things on its own?",
    answer: "No. The assistant shows you the old and the new value, and nothing changes until you accept. The drawing’s data, the part model and the plan each wait for your approval.",
  },
  {
    question: "Who chooses the steps and the tools?",
    answer: "Fixed machining rules do, using the tools your shop owns. The AI reads the drawing, explains the plan and answers your questions about it.",
  },
  {
    question: "What if a tool is in use, or we don’t own it?",
    answer: "The step is marked: waiting if the tool is busy, outsource if you don’t own it. You can also pick another tool yourself.",
  },
  {
    question: "Which parts does it work for?",
    answer: "Turned and milled parts. If there is no rule for a feature, it is marked for you to review. It is never left out or guessed.",
  },
  {
    question: "What do I get at the end?",
    answer: "An approved plan on screen and a PDF process sheet for the shop floor. An approved plan is locked, so a later change makes a new version and keeps the old one.",
  },
  {
    question: "What doesn’t it do yet?",
    answer: "It doesn’t choose the machine, set speeds and feeds, or work out cost and machining time. Those stay with your engineer.",
  },
  {
    question: "Can other users open my drawings?",
    answer: "No. Each drawing, with its part model and plans, belongs to the Rocetri account that uploaded it. Other accounts can’t open it.",
  },
];
