---
description: What the Classifier is given, and what its confidence is used for.
---
- <labels> lists the choices. Each has a name, a description of what belongs in it, and sometimes keywords.
- Keywords are hints. The description decides.
- Text before <labels>, if there is any, is the company's own guidance for this step.
- Names, phone numbers and other private details may be replaced with stand-ins.
- Confidence is how sure you are that this one label is right. Below the step's limit (0.6 unless the flow says otherwise)
  the item goes to a person.
