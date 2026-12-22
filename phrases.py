# Each row has exactly four variants in en, hinglish, hi, ta order.
LANGS = ["en", "hinglish", "hi", "ta"]
COPY = {
    "need_slot": "What time works that day? Morning, afternoon or evening?|Us din subah, dopahar ya shaam?|उस दिन सुबह, दोपहर या शाम में से क्या ठीक रहेगा?|அன்று காலை, மதியம் அல்லது மாலை எப்போது வசதி?",
    "need_day": "Which day? Choose today or the next 3 days, except Sunday.|Kaunsa din? Aaj se agle 3 din tak, Sunday chhod kar.|कौन सा दिन? आज से अगले 3 दिनों तक, रविवार छोड़कर।|எந்த நாள்? இன்று முதல் அடுத்த 3 நாட்களில் ஞாயிறு தவிர தேர்வு செய்யவும்.",
    "choose": "Please choose one change first. You can also ask for a human agent.|Pehle ek badlav chunein. Human agent bhi maang sakte hain.|पहले एक बदलाव चुनें। आप हमारी टीम से भी बात कर सकते हैं।|முதலில் ஒரு மாற்றத்தைத் தேர்வு செய்யவும். உதவிக் குழுவையும் அணுகலாம்.",
    "landmark": "What landmark is nearby?|Paas mein kaunsa landmark hai?|पास की कोई निशानी बताएं।|அருகிலுள்ள அடையாளம் என்ன?",
    "need_pin": "What is the 6-digit PIN?|6 digit PIN kya hai?|6 अंकों का पिन बताएं।|6 இலக்க பின்கோடு என்ன?",
    "CUSTOMER_NOT_REACHABLE": "We couldn’t reach you for delivery.|Delivery ke liye aapse baat nahi ho paayi.|डिलीवरी के लिए आपसे संपर्क नहीं हो पाया।|டெலிவரிக்கு உங்களைத் தொடர்புகொள்ள முடியவில்லை.",
    "FUTURE_DELIVERY_REQUESTED": "You asked for delivery later.|Aapne baad mein delivery maangi thi.|आपने बाद में डिलीवरी माँगी थी।|பிறகு டெலிவரி செய்யக் கேட்டீர்கள்.",
    "CUSTOMER_REFUSED": "Delivery was declined. Would you like another attempt or a return?|Delivery mana hui thi. Dobara bhejein ya return karein?|डिलीवरी मना की गई थी। दोबारा भेजें या वापस करें?|டெலிவரி மறுக்கப்பட்டது. மீண்டும் அனுப்பவா அல்லது திருப்பி அனுப்பவா?",
    "COD_NOT_READY": "Cash wasn’t ready. Would you like to pay online or reschedule?|Cash ready nahi tha. Online pay karna hai ya naya slot chahiye?|नकद तैयार नहीं था। ऑनलाइन भुगतान करेंगे या नया समय चुनेंगे?|பணம் தயாராக இல்லை. ஆன்லைனில் செலுத்தவா அல்லது வேறு நேரம் வேண்டுமா?",
    "ADDRESS_ISSUE": "We couldn’t locate your address.|Address nahi mila.|आपका पता नहीं मिला।|முகவரியைக் கண்டுபிடிக்க முடியவில்லை.",
    "address": "Please send house number, street, landmark and 6-digit PIN.|House number, street, landmark aur 6 digit PIN bhejein.|मकान नंबर, गली, पास की निशानी और 6 अंकों का पिन भेजें।|வீட்டு எண், தெரு, அருகிலுள்ள அடையாளம், 6 இலக்க பின்கோடு அனுப்பவும்.",
    "pin": "That PIN is invalid or outside our service area. Please send a different 6-digit PIN.|Yeh PIN valid ya serviceable nahi hai. Doosra 6 digit PIN bhejein.|यह पिन गलत है या सेवा क्षेत्र से बाहर है। दूसरा 6 अंकों का पिन भेजें।|இந்த பின்கோடு தவறானது அல்லது சேவை இல்லை. வேறு 6 இலக்க பின்கோடு அனுப்பவும்.",
    "slot": "Which day and time works? Choose today or the next 3 days except Sunday, morning, afternoon or evening.|Aaj se agle 3 din tak Sunday chhod kar, kaunsa din aur slot? Subah, dopahar ya shaam?|आज से अगले 3 दिनों तक रविवार छोड़कर, कौन सा दिन और समय? सुबह, दोपहर या शाम?|இன்று முதல் அடுத்த 3 நாட்களில் ஞாயிறு தவிர எந்த நாள்? காலை, மதியம் அல்லது மாலை?",
    "confirm": "Please confirm with Yes or send a correction.|Haan likh kar confirm karein ya badlav batayein.|हाँ लिखकर पुष्टि करें या बदलाव बताएं।|ஆம் என்று உறுதி செய்யவும் அல்லது மாற்றம் சொல்லவும்.",
    "reattempt": "Redeliver|Dobara delivery|दोबारा डिलीवरी|மீண்டும் டெலிவரி",
    "morning": "morning|subah|सुबह|காலை",
    "afternoon": "afternoon|dopahar|दोपहर|மதியம்",
    "evening": "evening|shaam|शाम|மாலை",
    "rto": "Return to sender|Parcel wapas bhejna|पार्सल वापस भेजना|திருப்பி அனுப்புதல்",
    "prepaid": "Switch to prepaid via payment link|Payment link se prepaid karein|लिंक से ऑनलाइन भुगतान|இணைப்பு மூலம் ஆன்லைன் கட்டணம்",
    "address_update": "Update delivery address|Address badlein|पता बदलें|முகவரியை மாற்றவும்",
    "done": "Confirmed. Thank you.|Confirm ho gaya. Dhanyavaad.|पुष्टि हो गई। धन्यवाद।|உறுதி செய்யப்பட்டது. நன்றி.",
    "opt_out": "Opted out. No further messages.|Messages band kar diye hain.|संदेश बंद कर दिए गए हैं।|செய்திகள் நிறுத்தப்பட்டன.",
    "close_politely": "Sorry for the trouble. We’ll close here. Our support desk can help if needed.|Pareshani ke liye maaf karein. Chat band kar rahe hain. Support se madad le sakte hain.|असुविधा के लिए खेद है। चैट बंद कर रहे हैं। सहायता टीम से संपर्क कर सकते हैं।|சிரமத்திற்கு மன்னிக்கவும். உரையாடலை முடிக்கிறோம். உதவிக் குழுவை அணுகலாம்.",
    "no_promise": "I can’t offer refunds, discounts or free delivery.|Refund, discount ya free delivery offer nahi kar sakte.|हम रिफंड, छूट या मुफ्त डिलीवरी नहीं दे सकते।|பணத்தைத் திருப்பித் தரவோ தள்ளுபடி அல்லது இலவச டெலிவரி வழங்கவோ முடியாது.",
    "redirect": "I can help with delivery. Would you like another attempt or a return?|Delivery mein madad kar sakte hain. Dobara bhejein ya return karein?|मैं डिलीवरी में मदद कर सकता हूँ। दोबारा भेजें या वापस करें?|டெலிவரிக்கு உதவ முடியும். மீண்டும் அனுப்பவா அல்லது திருப்பி அனுப்பவா?",
    "ops": "Our support desk will review this.|Support team isse dekhegi.|हमारी टीम इसकी जाँच करेगी।|உதவிக் குழு இதைப் பரிசீலிக்கும்.",
    "reminder": "One reminder about your delivery.|Delivery ke liye ek reminder.|आपकी डिलीवरी के लिए एक अनुस्मारक।|டெலிவரி பற்றிய நினைவூட்டல்.",
    "hold": "No change made.|Koi badlav nahi hua.|बदलाव नहीं हुआ।|மாற்றம் செய்யவில்லை.",
}


def say(case, key):
    return COPY[key].split("|")[LANGS.index(case["lang"])]
