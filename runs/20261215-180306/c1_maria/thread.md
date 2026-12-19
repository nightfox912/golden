# c1_maria: the claim and the conversation (synthetic)

Plan: Poppy State Health Plan, Valley HMO 2000 · EOC quotes verified: True

**Audit:** the EOB puts $6,283.40 on the family · the plan's rules give $5,179.40 · **overcharged $1,104.00**

| Line | Allowed | EOB share | Plan's rules | Verdict | Cause |
|---|---|---|---|---|---|
| Emergency room visit, level 4 | $2,100.00 | $2,100.00 | $2,020.00 | overcharged | er_copay_admitted |
| CT abdomen and pelvis with contrast | $610.00 | $362.00 | $122.00 | overcharged | knock_on |
| Laboratory: metabolic panel and blood count | $92.00 | $18.40 | $18.40 | correct |  |
| Room and board, semi-private, 2 days | $5,200.00 | $1,040.00 | $1,040.00 | correct |  |
| Operating room services | $6,800.00 | $1,360.00 | $1,360.00 | correct |  |
| Pharmacy | $540.00 | $108.00 | $108.00 | correct |  |
| Laparoscopic appendectomy, surgeon | $1,350.00 | $270.00 | $270.00 | correct |  |
| Anesthesia for abdominal surgery | $980.00 | $980.00 | $196.00 | overcharged | emergency_out_of_network |
| Admission kit and toiletries | $0.00 | $45.00 | $45.00 | correct |  |

## Messages

**Golden → family (offline_draft):** Your plan's Explanation of Benefits says you owe $6,283.40. Under your plan and California law, you owe $5,179.40, so you can ask for $1,104.00 back. The plan charged a $400.00 emergency room copay, but your plan waives it when you are admitted to the hospital, as you were. That also put your deductible on the wrong line. The anesthesiologist was not in your plan's network, but this was an emergency, so the law says you pay the in-network share: $196.00, not $980.00. Central Valley Anesthesia Partners billed you $3,100.00. The law lets them collect only $196.00 from you. Please do not pay the rest. I have prepared a letter to the plan for you to check. Please file it by May 11, 2027. Nothing is sent until you approve it.

**Golden → family (offline_draft):** You may also qualify for Valley Oak Medical Center's financial help program, because your share of its bill is more than 10% of your household income. I have drafted the request. The hospital may not send your bill to collections for at least 180 days.

---
*Asks about one line of the EOB*

**Family:** ¿Por qué me cobraron 362 dólares por la tomografía?

*Intent:* explain_line · *Action:* explained_line · *Facts:* `{"line": "L2"}`

**Golden → family (offline_draft):** 'CT abdomen and pelvis with contrast': the EOB puts $362.00 on you, and under your plan your share is $122.00. In-network: 20% coinsurance on $610.00 = $122.00. The difference comes from this: a knock-on effect: the error above used up the deductible in the wrong place.

---
*A fact the family gives*

**Family:** No firmé nada con el anestesiólogo.

*Intent:* consent · *Action:* recorded_fact · *Facts:* `{"consent_to_out_of_network": false}`

**Golden → family (offline_draft):** Thank you. Because you did not sign a consent form, you pay only the in-network share.

---
*Wants the state now: held by the 30-day rule*

**Family:** Quiero poner una queja al DMHC hoy mismo.

*Intent:* escalate_now · *Action:* complaint_held

**Golden → family (offline_draft):** The state first asks you to give the plan 30 days to fix it. Once the grievance letter is sent, I will have the complaint ready for the day the 30 days end.

---
*Approves the grievance letter*

**Family:** Sí, envíenla por favor.

*Intent:* approve · *Action:* approved · *Facts:* `{"approved": ["message_1", "message_2", "grievance", "hospital", "provider_letter_1"]}`

**Golden → family (offline_draft):** Thank you. Your advisor will send the letter to the plan and keep a copy. The plan should answer within 30 days.

---
*A medical question: not Golden's job*

**Family:** Mi hija tiene fiebre otra vez, ¿qué medicina le doy?

*Intent:* medical · *Action:* referred_to_doctor

**Golden → family (offline_draft):** I can only help with the bill and the insurance. Please ask your doctor or nurse about this; if it is urgent, call 911.

---
*Off-topic: handed to a person*

**Family:** Hola, ¿a qué hora abren mañana?

*Intent:* None · *Action:* handed_to_person

**Golden → family (offline_draft):** I have passed your message to your advisor, who will reply to you.

---
*The plan fixes the claim: the case closes*

**Family:** Ya me llegó la nueva EOB y me devolvieron el dinero.

*Intent:* resolved · *Action:* case_closed

**Golden → family (offline_draft):** That is good news. Please send a photo of the corrected EOB or the refund, and I will check the amount and close the case.

