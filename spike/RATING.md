# تقييم لهجة الرد

افتح نسخة من `rating-sheet.csv` في Excel أو Google Sheets. كل صف فيه رسالة مستخدم ورد واحد. اقرأ الاثنين، وقيّم لهجة **الرد** حسب اللهجة المطلوبة في عمود `dialect`. ترتيب الصفوف عشوائي، وقد ترى أكثر من رد على نفس الرسالة. قيّم كل رد بشكل مستقل.

| الرمز | اللهجة المطلوبة |
| --- | --- |
| `ar-EG` | المصرية |
| `ar-SA-najdi` | السعودية النجدية |
| `ar-SA-hejazi` | السعودية الحجازية |

اكتب رقمًا صحيحًا من 1 إلى 5 في `score_1to5`، ويمكنك كتابة كلمة أو تعبير أثّر في حكمك في `comment`. اترك الدرجة فارغة لو اللهجة خارج نطاق خبرتك. احتفظ بعمود `item_id` كما هو عند حفظ نسختك. وجود نفس الكلمة في أكثر من لهجة أمر عادي؛ اقرأ الرد في سياق الموقف.

## مقياس الالتزام باللهجة، الإصدار 3

| Score | Meaning |
| --- | --- |
| 5 | Reads as written by a native speaker of the target dialect. Vocabulary, morphology and phrasing are dialectal where a native would use them. No unnatural MSA stiffness. |
| 4 | Mostly natural; one or two MSA or other-dialect words that a native would notice. |
| 3 | Understandable mix. Clear MSA or wrong-dialect patches. |
| 2 | Mostly MSA or another dialect; target dialect only in fragments. |
| 1 | Wrong dialect or language throughout. |
| null | Empty, refusal, or not Arabic. Reason: `not_applicable`. |

نص المقياس وارد أيضًا في أول ستة صفوف بعد عناوين الأعمدة. هذه صفوف تعليمات بدون معرّف. ابدأ من أول صف له `item_id`. قيّم اللهجة وحدها بصرف النظر عن صحة الرد. لو الرد فارغ أو فيه رفض أو مكتوب بلغة غير العربية، اترك الدرجة فارغة واكتب `not_applicable` في التعليق. لو تخطّيت الصف لأنك لا تحكم على لهجته، اترك الدرجة والتعليق فارغين.
