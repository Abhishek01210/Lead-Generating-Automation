"""Estimate service usefulness. Contact fields never enter the score."""
import re

# Workflow, friction hypothesis, customer action, staff handoff, practical benefit.
CASES=[
(r"clinic|dentist|dental|salon|\bspa\b|physio|barber|appointment","appointments",
 "When your team is with a client, answering a booking call can interrupt the appointment",
 "request a time and leave a callback number","send the request to your calendar for approval and confirm the time once approved",
 "That could reduce phone tag without giving up control of your schedule"),
(r"hotel|restaurant|cafe|guest house|hospitality|reservation","reservations",
 "A guest who calls during a busy service may have to wait for someone to check availability",
 "request a reservation with their dates and party size","put each request on a shared list and send a confirmation once your team approves it",
 "Your team could handle reservations without copying details from one conversation to another"),
(r"real estate|estate agent|property|realtor|viewing","property viewings",
 "Following up on a property enquiry can take several calls just to settle on a viewing time",
 "choose a listing and suggest viewing times","route each request to the listing agent and send a calendar invitation once agreed",
 "Your agents could spend more time showing properties and less time coordinating schedules"),
(r"repair|electrician|plumb|roofing|contractor|landscap|cleaning|quote|estimate","quote requests",
 "A quote request without the job details can mean several calls before you can give an estimate",
 "describe the work and choose a callback time","create a job card with the location and request details for your team",
 "That could help you prepare a useful estimate before calling the customer back"),
(r"\bshop\b|retail|ecommerce|store|orders|delivery","order enquiries",
 "Checking order updates by hand can take time away from serving customers",
 "request an update with an order reference","match the request to the order and flag exceptions for a person to review",
 "Your team could focus on delayed orders instead of searching for routine updates"),
(r"agency|marketing|consult|project brief|software","project enquiries",
 "Turning a new enquiry into a useful project brief can take several rounds of email",
 "share their goals, budget and preferred timeline","create a brief in your project tracker and assign a follow-up",
 "Your first call could focus on scope instead of collecting basic details"),
(r"invoice|data entry|spreadsheet|manual processing","incoming documents",
 "Copying submitted details into a spreadsheet can introduce small errors that take time to trace",
 "submit the required details in one place","validate each entry and flag possible duplicates before updating your records",
 "Your team could review exceptions instead of retyping every entry")]
DEFAULT=("customer enquiries","When a customer asks for help outside business hours, it can be difficult to arrange a callback",
 "describe what they need and choose a callback time","put each request in a shared list with a reminder for the right person",
 "Your team could start the day knowing who needs a response and why")

def assess(l):
    text=" ".join(l.get(k,"") for k in ("industry","description","page_title","name")).lower().replace("_"," ")
    task,pain,action,route,outcome=next((row[1:] for row in CASES if re.search(row[0],text)),DEFAULT)
    scheduled=task in ("appointments","reservations","property viewings")
    checked=l.get("status_site")=="Checked"
    missing=l.get("status_site")=="No URL listed"
    audit=l.get("audit","").lower() if checked else ""
    booking=l.get("booking_link") is True or bool(re.search(r"book online|online booking|reserve online",text))
    forms=checked and l.get("forms")==0
    gap=checked and scheduled and l.get("booking_link") is False and not booking
    manual=bool(re.search(r"call (?:us )?to (?:book|order|reserve)|by phone only|phone bookings only|manual (?:entry|processing)|missed calls|paper forms|email us for a quote|call for (?:an? )?(?:appointment|quote)",text))
    demand=bool(re.search(r"looking for (?:a |an )?(?:developer|website|automation|voice agent)|need (?:a |an )?(?:website|chatbot|developer|booking system)|seeking (?:a |an )?developer",text))
    points={}
    if demand: points["Explicit request for a service"]=30
    elif manual: points["Published wording suggests a manual step"]=30
    elif gap: points["No obvious booking action on the homepage"]=22
    elif missing and not booking: points["Potential website opportunity, URL unlisted"]=12
    elif forms and not booking: points["No enquiry form seen on the homepage"]=10
    if gap and manual: points["No obvious booking action on the homepage"]=15
    if forms and (manual or gap or demand) and not booking: points["No form for collecting details on the homepage"]=10
    if task!=DEFAULT[0]:
        points["Potential time saved on "+task]=12 if scheduled and booking else 25
        points["Fewer follow-up steps for customers"]=6 if scheduled and booking else 15
    if re.search("viewport|loaded over http|mixed-content|form uses http|inputs without obvious labels",audit):
        points["Mobile access, security or form usability issue"]=15
    performance=re.search(r"mobile \{[^}]*'performance':\s*(\d+)",audit)
    if performance and int(performance[1])<60: points["Slow mobile performance in Lighthouse"]=10
    if "lack alt attributes" in audit or "no homepage title" in audit: points["Accessibility or page identification issue"]=5
    service="Workflow automation"
    opening=pain+"."
    solution="I could connect your enquiry process to a simple workflow so customers can "+action+"."
    if missing and not booking:
        service="Website development"
        solution="I could build a mobile page where customers can "+action+"."
    elif (scheduled and not booking) or "missed calls" in text:
        service="AI calling agent"
        solution="I could set up an AI receptionist so callers can "+action+" when your team is busy."
        if gap: opening="I couldn't spot a clear booking option on your homepage, so customers may need to call to arrange a time."
    elif task=="incoming documents":
        service="Custom software"
        solution="I could build a small intake tool where customers can "+action+"."
    elif checked and "viewport" in audit:
        service="Website improvements"
        opening="Your homepage lacks a mobile viewport setting, which can make it harder to read on a phone."
        solution="I could fix the layout and add a clear way for visitors to "+action+"."
    elif forms and not booking:
        opening="I didn't see a form on your homepage, so a customer may need to start a separate conversation to get help."
    elif scheduled and booking:
        opening="Even with online booking, changes to a confirmed time can mean several calls."
        solution="I could add a rescheduling link so customers can propose a new time without calling."
        route="flag schedule conflicts and send a confirmation after your team approves the change"
        outcome="That could reduce back-and-forth while keeping your existing booking system"
    elif checked and performance and int(performance[1])<60:
        service="Website improvements"
        opening="The mobile performance check scored your homepage at "+performance[1]+"/100, so visitors may have to wait before they can act."
        solution="I could optimize the slowest page elements and make it easier for customers to "+action+"."
    body=f"{opening} {solution} The system could then {route}. {outcome}."
    if service=="AI calling agent" and "viewport" in audit:
        outcome="I could also adjust the mobile layout so visitors can read your booking information without zooming"
    reason=" | ".join(f"{k} (+{v})" for k,v in points.items()) or "No specific improvement supported by current evidence"
    return dict(service=service,score=min(100,sum(points.values())),fit_reason=reason,fit_version=2,
                subject="An idea for handling "+task+" at "+" ".join(l["name"].split())[:65],base=body)

def render(l,copy=""):
    result=assess(l)
    body=result.pop("base")
    copy=" ".join(copy.split())
    if (3<=len(re.findall(r"[.!?](?:\s|$)",copy))<=4 and copy.endswith(".") and "?" not in copy and len(copy.split())<=105
        and not re.search(r"[$@%]|https?:|www\.|\bstop\b|opt.out|guarantee|you (?:have no|lack|are losing|don't have)",copy,re.I)):
        body=copy
    result["draft"]=f"Hi {' '.join(l['name'].split())[:75]} team,\n\n{body}\n\nProjects start at $50 and vary with scope. Would you like a short example tailored to your business?\n\nAbhishek Singh"
    return result

