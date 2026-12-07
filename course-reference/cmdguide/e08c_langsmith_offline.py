# מודול 08b, ‏evaluation_tools_self_study: ‏langsmith.evaluate שרץ מקומית לגמרי (בלי מפתח ובלי העלאה), כמו במחברת
# ה-"target" כאן הוא פונקציה דטרמיניסטית (לא AI), שמחזירה תוצאות קבועות לכל מקרה
import os, uuid                                                # מזהים ייחודיים ל-Example
from datetime import datetime, timezone                        # created_at חובה ב-Example
os.environ["LANGSMITH_TRACING"] = "false"                      # לא שולחים traces לשום מקום
from langsmith import Client, schemas                          # Client + מחלקת Example
from langsmith.evaluation import evaluate                      # מריץ target על dataset ומפעיל evaluators

EXAMPLES = [                                                   # מקרים: inputs (מה שולחים) + outputs (מה מצופה)
    {"inputs": {"case_id": "refund-1"}, "outputs": {"outcome_in": ["answered"], "tools_called": ["search_policy"]}},
    {"inputs": {"case_id": "credit-2"}, "outputs": {"outcome_in": ["approval_required"], "tools_called": ["issue_service_credit"]}},
]
LOCAL = [schemas.Example(id=uuid.uuid4(), dataset_id=uuid.uuid4(), created_at=datetime.now(timezone.utc), **e) for e in EXAMPLES]  # dataset מקומי

FAKE_RUNS = {"refund-1": {"outcome": "answered", "tools": ["search_policy"]},          # "מה האפליקציה עשתה" (קבוע)
             "credit-2": {"outcome": "answered", "tools": ["lookup_customer"]}}         # כאן היא טעתה בכוונה
def target(inputs: dict) -> dict:                              # מה שנבדק: מקבל inputs ומחזיר outputs
    return FAKE_RUNS[inputs["case_id"]]                        # בקורס: replay של ריצה מוקלטת
def outcome_ok(outputs: dict, reference_outputs: dict) -> bool:  # evaluator: פונקציה רגילה שמחזירה bool/ציון
    return outputs["outcome"] in reference_outputs["outcome_in"]  # התוצאה ברשימת המותרות?
def tools_ok(outputs: dict, reference_outputs: dict) -> bool:  # evaluator שני
    return set(reference_outputs["tools_called"]) <= set(outputs["tools"])  # כל הכלים הנדרשים נקראו?

results = evaluate(target, data=LOCAL, evaluators=[outcome_ok, tools_ok], num_repetitions=1,  # num_repetitions: כמה פעמים כל מקרה
                   max_concurrency=0, upload_results=False, experiment_prefix="demo",  # upload_results=False: הכל נשאר מקומי
                   client=Client(api_key="not-used-offline"))  # Client "ריק", כמו במחברת
for row in results:                                            # שורה לכל מקרה
    scores = {r.key: bool(r.score) for r in row["evaluation_results"]["results"]}  # ציון לכל evaluator
    print(row["example"].inputs["case_id"], scores)            # מה עבר ומה נכשל
