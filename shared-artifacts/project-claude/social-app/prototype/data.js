// Made-up company, people and records. `min` is how many minutes ago something happened.
const PEOPLE={
  ravi:{name:'Ravi Kumar',role:'Owner',access:'owner'},
  asha:{name:'Asha Menon',role:'Brand manager',access:'manager'},
  imran:{name:'Imran Qureshi',role:'Accounts',access:'manager'},
  lakshmi:{name:'Lakshmi Devi',role:'Packing supervisor',access:'member'},
  suresh:{name:'Suresh Patil',role:'Stores and dispatch',access:'member'},
  divya:{name:'Divya Nair',role:'Sales',access:'member'},
  kiran:{name:'Kiran Das',role:'Web developer',access:'member'},
  farhan:{name:'Farhan Shaikh',role:'Guntur Chilli Traders',outside:true},
  devil:{name:'Devil',role:'Your work assistant',bot:true}
};
const STAFF=['ravi','asha','imran','lakshmi','suresh','divya','kiran'];

// How each app would really be connected:
//   mcp  a ready-made MCP connector exists (seen in Claude's connector directory, 23 Dec 2026; GitHub publishes its own)
//   hub  through a paid or free connector hub such as Zapier or Composio
//   own  Devil.ai writes the connector itself
const CATS={money:['Money and accounts','wallet'],sell:['Selling and customers','handshake'],shop:['Shop and delivery','package'],
  mail:['Mail, chat and calls','mail'],docs:['Files and notes','file-text'],plan:['Tasks and projects','list-checks'],
  people:['People and HR','users'],make:['Design and marketing','palette'],more:['Hubs and builders','plug']};
const APPS=[
 ['tally','TallyPrime','money','own','Ledgers, bills, stock and who owes what',['Draft a purchase entry','Draft a payment entry*'],1],
 ['razorpay','Razorpay','money','mcp','Payments, refunds and payment links',['Create a payment link','Give a refund*'],1],
 ['zohobooks','Zoho Books','money','mcp','Invoices, expenses and contacts',['Create an invoice','Record an expense']],
 ['cashfree','Cashfree','money','mcp','Payment links, orders and settlement reports',['Create a payment link','Give a refund*']],
 ['quickbooks','QuickBooks','money','mcp','Accounts, bills and reports',['Create a bill','Send an invoice']],
 ['xero','Xero','money','mcp','Cash position, payables and receivables',['Look up what is due']],
 ['stripe','Stripe','money','mcp','Payments and balances',['Create a payment link','Give a refund*']],
 ['paypal','PayPal','money','mcp','Invoices, orders and disputes',['Create an invoice']],
 ['busy','Busy','money','own','Ledgers, bills and stock',['Draft a purchase entry']],
 ['zohocrm','Zoho CRM','sell','mcp','Leads, deals and contacts',['Add a lead','Move a deal'],1],
 ['hubspot','HubSpot','sell','mcp','Contacts, companies and deals',['Add a contact','Update a deal']],
 ['salesforce','Salesforce','sell','mcp','Accounts, deals and cases',['Update a record']],
 ['zohodesk','Zoho Desk','sell','mcp','Customer tickets',['Create a ticket','Reply to a ticket*']],
 ['zendesk','Zendesk','sell','mcp','Customer tickets and help articles',['Update a ticket']],
 ['intercom','Intercom','sell','mcp','Customer conversations',['Search conversations']],
 ['freshdesk','Freshdesk','sell','hub','Customer tickets',['Create a ticket']],
 ['indiamart','IndiaMART','sell','own','New buyer enquiries',['Add the enquiry to your CRM']],
 ['shopify','Shopify','shop','mcp','Orders, products and customers',['Update a product','Look up an order'],1],
 ['woo','WooCommerce','shop','hub','Orders and products',['Update stock']],
 ['shiprocket','Shiprocket','shop','own','Shipments and tracking',['Book a pickup*']],
 ['delhivery','Delhivery','shop','own','Shipments and tracking',['Book a pickup*']],
 ['gmail','Gmail','mail','mcp','Mail you choose to share',['Draft a reply','Send a mail*'],1],
 ['m365','Microsoft 365','mail','mcp','Outlook, Teams, SharePoint and OneDrive',['Search mail and files']],
 ['gcal','Google Calendar','mail','mcp','Your meetings and free times',['Book a meeting'],1],
 ['calendly','Calendly','mail','mcp','Bookings and open slots',['Share a booking link']],
 ['zoom','Zoom','mail','mcp','Meeting recordings and summaries',['Fetch a meeting summary']],
 ['slack','Slack','mail','mcp','Channels you choose to share',['Post a message']],
 ['whatsapp','WhatsApp Business','mail','own','Delivery status of alerts only',['Send an alert to staff*'],1],
 ['drive','Google Drive','docs','mcp','Files you choose to share',['Create a file','Copy a file'],1],
 ['sheets','Google Sheets','docs','mcp','Sheets you choose to share',['Add a row'],1],
 ['notion','Notion','docs','mcp','Pages and databases',['Create a page','Update a page']],
 ['dropbox','Dropbox','docs','mcp','Files and folders',['Create a shared link']],
 ['box','Box','docs','mcp','Files and folders',['Search files']],
 ['airtable','Airtable','docs','mcp','Bases and records',['Add records']],
 ['atlassian','Jira and Confluence','plan','mcp','Issues, pages and projects',['Create an issue','Comment on an issue']],
 ['github','GitHub','plan','mcp','Code, issues and pull requests',['Open an issue','Comment on a pull request','Merge a pull request*'],1],
 ['asana','Asana','plan','mcp','Tasks, projects and goals',['Create a task']],
 ['clickup','ClickUp','plan','mcp','Tasks and comments',['Create a task']],
 ['trello','Trello','plan','mcp','Boards and cards',['Create a card']],
 ['monday','monday.com','plan','mcp','Boards and items',['Create an item']],
 ['linear','Linear','plan','mcp','Issues and projects',['Create an issue']],
 ['darwinbox','Darwinbox','people','mcp','Leave, attendance and hiring',['Apply for leave','File an expense']],
 ['zohopeople','Zoho People','people','mcp','Staff records and leave',['Apply for leave']],
 ['keka','Keka','people','own','Leave, attendance and payslips',['Apply for leave']],
 ['instagram','Instagram','make','own','Your business posts and comments',['Publish an approved post*'],1],
 ['canva','Canva','make','mcp','Designs and templates',['Create a design']],
 ['figma','Figma','make','mcp','Design files',['Fetch a design']],
 ['adobe','Adobe','make','mcp','Photos, PDFs and designs',['Edit a photo','Combine PDFs']],
 ['miro','Miro','make','mcp','Whiteboards',['Create a board item']],
 ['mailchimp','Mailchimp','make','mcp','Campaigns and audiences',['Draft a campaign']],
 ['zapier','Zapier','more','mcp','Reaches 10,000+ more apps, by Zapier\'s count',['Run an action in another app*']],
 ['make','Make','more','mcp','Your automations',['Run a scenario*']],
 ['n8n','n8n','more','mcp','Your own workflows',['Run a workflow*']],
 ['anymcp','Any MCP server','more','mcp','Paste the address of a tool your team built',['Use the tools it offers*']]
].map(([id,name,cat,route,reads,does,on])=>({id,name,cat,route,reads,does,on:!!on}));
const ROUTE={mcp:'Ready-made connector',hub:'Through a hub',own:'Devil.ai builds it'};

// What a person may do in the company. These four names and limits come from Devil Flow itself.
const ACCESS={owner:['Owner','Decides, adds people and links apps'],manager:['Manager','Can say yes to what is sent to them'],member:['Member','Starts work and finishes tasks'],viewer:['Viewer','Looks, changes nothing']};
// Who may say yes. Kept apart from servers and roles on purpose: no role can change this.
const RULES={
  money:{name:'Payments and purchases',bands:[[10000,['imran','ravi']],[Infinity,['ravi']]]},
  discount:{name:'Discount above 10%',bands:[[Infinity,['ravi']]]},
  public:{name:'Anything the public will see',bands:[[Infinity,['asha','ravi']]]},
  other:{name:'Anything else, no money',bands:[[Infinity,['ravi','asha','imran']]]}};
const BACKUP='asha';

// What a server role may allow.
const PERMS={post:['Write in rooms','message-square'],apps:['Ask Devil about shared apps','plug'],notice:['Send notices to this server','megaphone'],
  tidy:['Remove other people\'s messages','trash-2'],people:['Add and remove people','user-plus'],rooms:['Make and change rooms','layers'],roles:['Make and give roles','badge-check']};
const TINTS=['gold','green','blue','violet','teal','grey'];
const SERVER_ICONS=['users','factory','wallet','shopping-bag','palette','truck','store','megaphone','folder','building-2'];
const role=(id,name,tint,can,x={})=>({id,name,tint,can:Object.fromEntries(can.split(' ').filter(Boolean).map(k=>[k,true])),...x});
const LEAD=()=>role('lead','Lead','gold',Object.keys(PERMS).join(' '));
const BASE=(can='post apps')=>role('all','Everyone here','grey',can);
const PARTNER=()=>role('partner','Partner','teal','post',{out:true});
// Ready-made starting points: [name, what it is for, icon, roles, rooms as [section, name, only leads write, only these roles see, partners see]]
const PLANS={
  team:['A team','For people who work together every day','users',()=>[LEAD(),role('senior','Senior','blue','post apps notice tidy'),BASE()],[['General','Notices',1],['General','Daily work'],['Private','Leads only',0,['lead']]]],
  shift:['A shift or branch','For a floor, a shop or a location','factory',()=>[LEAD(),role('shift','Shift lead','green','post apps notice people tidy'),BASE()],[['General','Notices',1],['Floor','Today'],['Floor','Machines and repairs']]],
  project:['A project','For work that ends','folder',()=>[LEAD(),role('helper','Helper','violet','post'),BASE()],[['Project','Plan',1],['Project','Discussion'],['Project','Files and photos']]],
  partner:['With a partner','For a supplier, an agency or a big customer','handshake',()=>[LEAD(),PARTNER(),BASE()],[['Shared','With the partner',0,null,1],['Only us','Before we reply']]],
  blank:['Start empty','One room. You add the rest.','layers',()=>[LEAD(),BASE()],[['General','General']]]};

// The personal side. Kept in its own store: nothing on the work side reads from here.
const FRIENDS={meera:{name:'Meera Kumar',role:'Sister'},arjun:{name:'Arjun Rao',role:'College friend'},nila:{name:'Nila Joseph',role:'Neighbour'},
  kabir:{name:'Kabir Sethi',role:'Cricket club'},tara:{name:'Tara Iyer',role:'School friend'}};
function personal(ago){
  const m=(by,min,text,pic)=>({id:'pm'+by+min,by,t:ago(min),text,pic});
  return {
  pals:{ravi:['meera','arjun','nila','suresh'],suresh:['ravi','kabir'],asha:['tara','divya'],divya:['asha','nila'],imran:['kabir'],lakshmi:['nila']},
  close:{ravi:['meera'],asha:['tara']},asks:{ravi:['kabir'],divya:['tara']},blocked:{},
  chats:[
   {id:'p:meera-ravi',per:true,who:['meera','ravi'],msgs:[m('meera',95,'Amma asks if you are coming on Sunday.'),m('ravi',90,'Yes. I will bring the sweets.'),m('meera',14,'Bring the kids\' kites too!')]},
   {id:'p:cricket',per:true,name:'Sunday cricket',icon:'users',who:['ravi','suresh','arjun','kabir'],msgs:[m('arjun',340,'7 am at the school ground?'),m('suresh',330,'I am in.'),m('kabir',300,'Bringing two new balls.')]},
   {id:'p:arjun-ravi',per:true,who:['arjun','ravi'],msgs:[m('arjun',1600,'Twenty years since college. Can you believe it?')]},
   {id:'p:asha-divya',per:true,who:['asha','divya'],msgs:[m('divya',150,'Movie on Friday?'),m('asha',140,'Yes, but not the late show.')]}],
  status:[
   {id:'ps1',by:'meera',t:ago(70),pic:'kites',text:'The terrace is ready for Sankranti.'},
   {id:'ps2',by:'arjun',t:ago(400),text:'Day 12 of running. My knees have questions.'},
   {id:'ps3',by:'tara',t:ago(200),text:'New city, same filter coffee.'},
   {id:'ps4',by:'suresh',t:ago(500),text:'My daughter came first in the 100 metres.',to:'close'}],
  shares:[
   {id:'sh1',by:'meera',t:ago(230),pic:'kites',text:'Last year\'s kite photo. Who won?',likes:['ravi','arjun'],talk:[{by:'arjun',t:ago(220),text:'Clearly not Ravi.'}]},
   {id:'sh2',by:'nila',t:ago(600),text:'Does anyone need tomato saplings? I have twelve too many.',likes:[],talk:[]},
   {id:'sh3',by:'divya',t:ago(700),text:'Finished my first 5 km run!',likes:['asha'],talk:[]},
   {id:'sh4',by:'tara',t:ago(260),to:'all',text:'Moved to a new city and found a library that stays open till ten. Small joys.',likes:['nila','kabir'],talk:[]},
   {id:'sh5',by:'kabir',t:ago(900),to:'all',text:'Our cricket club needs two more players on Sundays. Beginners are welcome.',likes:['arjun'],talk:[]},
   {id:'sh6',by:'ravi',t:ago(1300),to:['meera','arjun'],text:'Found our old school photo. You two have not changed.',likes:['meera'],talk:[]}],
  loc:{meera:{to:['ravi'],start:ago(20),until:ago(-40),spot:1}},hide:{},
  todo:{ravi:[{id:'td1',text:'Book train tickets for Sunday'},{id:'td2',text:'Pay the school fee',done:true}],asha:[{id:'td3',text:'Return library books'}]},
  days:{meera:'Birthday on 2 January',arjun:'College reunion on 9 January',tara:'Birthday on 11 January'}};
}
// Answers given on the last six days, oldest first. Made up. Today is counted live.
const PAST_ANSWERS=[5,3,6,4,1,7];

// Analytics boards: [period] -> tiles, a daily or weekly series, and a ranked list. All figures made up.
const BOARDS={
 money:{name:'Money',icon:'wallet',src:'tally',unit:'Money in, ₹ thousand',list:'Who owes you',
  week:{tiles:[['Money in','₹6.4 lakh','Up from ₹5.8 lakh'],['Money out','₹4.9 lakh','Bills and salaries'],['Owed to you','₹8.2 lakh','₹2.1 lakh is late'],['You owe','₹3.1 lakh','₹84,480 due Friday']],series:[92,64,118,85,40,133,108]},
  month:{tiles:[['Money in','₹24.6 lakh','Up from ₹22.9 lakh'],['Money out','₹20.3 lakh','Chilli was the biggest'],['Owed to you','₹8.2 lakh','₹2.1 lakh is late'],['You owe','₹3.1 lakh','₹84,480 due Friday']],series:[560,610,650,640]},
  rows:[['Sri Balaji Stores',320,'₹3.2 lakh'],['Vijayawada Mart',210,'₹2.1 lakh, late'],['Hyderabad Fresh',180,'₹1.8 lakh'],['Others',110,'₹1.1 lakh']]},
 sales:{name:'Sales',icon:'shopping-bag',src:'zohocrm',unit:'Orders',list:'Best sellers',
  week:{tiles:[['Orders','46','Up from 39'],['Worth','₹7.1 lakh','₹15,400 each'],['New enquiries','18','5 not called yet'],['Won','7','Out of 18']],series:[6,5,9,7,3,8,8]},
  month:{tiles:[['Orders','171','Up from 158'],['Worth','₹25.9 lakh','₹15,100 each'],['New enquiries','64','5 not called yet'],['Won','27','Out of 64']],series:[38,42,45,46]},
  rows:[['Turmeric 200 g',410,'410 cartons'],['Red chilli 500 g',330,'330 cartons'],['Jaggery cubes',260,'260 cartons'],['Cumin 100 g',140,'140 cartons']]},
 factory:{name:'Factory',icon:'factory',src:'sheets',unit:'Jars packed',list:'Stock left, in kg',
  week:{tiles:[['Jars packed','7,420','Goal is 7,000'],['Sent on time','94%','2 orders were late'],['Waste','1.8%','Down from 2.3%'],['Machine stops','3','Line 1 sealer, twice']],series:[1080,1150,990,1110,720,1130,1240]},
  month:{tiles:[['Jars packed','28,900','Goal is 28,000'],['Sent on time','92%','9 orders were late'],['Waste','2.1%','Down from 2.6%'],['Machine stops','11','Line 1 sealer, 7 times']],series:[6900,7180,7400,7420]},
  rows:[['Turmeric',640,'640, about 8 days'],['Chilli',480,'480, 20 more on Monday'],['Jaggery',210,'210, going fast'],['Cumin',160,'160, not counted yet']]},
 brand:{name:'Brand',icon:'megaphone',src:'instagram',unit:'People reached',list:'Best posts',
  week:{tiles:[['People reached','18,200','Up from 14,900'],['New followers','312','9,840 in all'],['Posts out','4','1 waiting for a yes'],['Comments','146','12 need a reply']],series:[1900,2100,2600,2400,3900,2800,2500]},
  month:{tiles:[['People reached','66,400','Up from 58,100'],['New followers','1,120','9,840 in all'],['Posts out','15','1 waiting for a yes'],['Comments','530','12 need a reply']],series:[14800,16100,17300,18200]},
  rows:[['How we roast cumin',72,'7,200 people'],['Packing day',51,'5,100 people'],['Jaggery laddu',38,'3,800 people']]}};
const BOARD_WHO={money:['ravi','imran'],sales:['ravi','asha','divya'],factory:['ravi','lakshmi','suresh'],brand:['ravi','asha','divya']};

// News topics: [name, section, icon]. The first ones a person gets come from their job.
const TOPICS={ai:['AI at work','tech','sun'],machines:['Factory machines','tech','settings'],online:['Selling online','tech','shopping-bag'],safety:['Staying safe online','tech','shield-check'],
 prices:['Crop and raw material prices','money','package'],banks:['Banks and interest rates','money','wallet'],fuel:['Fuel and transport','money','truck'],exports:['Exports','money','building-2'],
 food:['Food and spices','trade','store'],packs:['Packaging','trade','palette'],shoppers:['What shoppers want','trade','users']};
const SECTIONS={tech:'Tech',money:'Economy',trade:'Your industry'};
const JOB_TOPICS={ravi:['prices','banks','ai','food'],asha:['shoppers','packs','online','ai'],imran:['banks','prices','safety'],lakshmi:['machines','packs','food'],suresh:['fuel','prices','machines'],divya:['shoppers','online','exports','food'],kiran:['ai','online','safety']};
// Invented stories. They name no publisher, company or official on purpose.
const NEWS=[
 {id:'n1',topic:'prices',h:3,title:'Chilli prices soften as the new crop arrives',text:'Traders in this sample story expect lower prices for about three weeks, then a rise before the wedding season.',so:'You have 480 kg. Buying the next lot in January may cost less.'},
 {id:'n2',topic:'ai',h:5,title:'Small firms use AI to read bills, not to write emails',text:'In this sample story, owners say typing work is where AI saves the most time.',so:'Your bills are already checked before you see them.'},
 {id:'n3',topic:'banks',h:7,title:'Lenders make short-term loans easier for small firms',text:'This sample story says banks now look at sales records as well as property.',so:'Imran could compare this with your current limit.'},
 {id:'n4',topic:'machines',h:9,title:'Low-cost sensors warn before a sealing machine stops',text:'A made-up factory cut its stops by a third after adding heat sensors.',so:'Line 1 sealer stopped twice this week.'},
 {id:'n5',topic:'packs',h:11,title:'Refill pouches grow faster than glass jars',text:'Shoppers in this sample story like pouches for daily use and jars for gifts.',so:'Useful for the gift box project.'},
 {id:'n6',topic:'fuel',h:13,title:'Truck rates may rise in the festival weeks',text:'Transporters in this sample story ask for bookings ten days early.',so:'Dispatches before 13 January are worth booking now.'},
 {id:'n7',topic:'shoppers',h:15,title:'Buyers ask where their spices were grown',text:'In this sample story, a farm name on the pack sold better than a discount.',so:'The smoky chilli label is not printed yet.'},
 {id:'n8',topic:'online',h:20,title:'Short recipe videos beat product photos',text:'A made-up test found that people stayed three times longer on recipes.',so:'Your best post this week was a how-to.'},
 {id:'n9',topic:'safety',h:26,title:'Fake bank-change messages target accounts teams',text:'The sample story advises calling a supplier on a known number before changing bank details.',so:'Check every new bank detail by phone.'},
 {id:'n10',topic:'exports',h:30,title:'Gulf shops look for smaller spice packs',text:'Importers in this sample story want 50 g and 100 g packs.',so:'You already pack cumin at 100 g.'},
 {id:'n11',topic:'food',h:34,title:'Jaggery sweets have a strong season',text:'Shops in this sample story are ordering earlier than last year.',so:'You have 210 kg of jaggery and it is going fast.'}];

// ---------- my work ----------
// One sample goal each: [name, done, total, unit]. Task counts beside it are live.
const GOALS={ravi:['Sankranti plan',4,6,'steps'],asha:['Smoky chilli launch',5,8,'steps'],imran:['December bills checked',42,60,'bills'],lakshmi:['Hyderabad order',1240,1800,'jars'],
  suresh:['Dispatches before Sankranti',9,14,'orders'],divya:['Calls to new customers',11,18,'calls'],kiran:['Faster order page',7,10,'steps']};
const PR_ST={review:['Waiting for review','clock'],changes:['Changes asked','message-square'],ready:['Ready to merge','check-check'],merged:['Merged','git-merge']};
const seedPrs=ago=>[
 {id:'pr42',no:42,title:'Show the delivery date on the order page',by:'kiran',rev:'asha',st:'review',t:ago(190),files:4,tests:12,about:'Customers keep asking when an order will come. This shows the date under the price.',talk:[]},
 {id:'pr41',no:41,title:'Fix the pincode box on small phones',by:'kiran',rev:'asha',st:'changes',t:ago(1500),files:2,tests:9,about:'The box was cut off on narrow screens.',talk:[{by:'asha',t:ago(260),text:'Better. But the Save button now hides behind the keyboard.'}]},
 {id:'pr39',no:39,title:'Load product photos faster',by:'kiran',rev:'imran',st:'ready',t:ago(2900),files:3,tests:15,about:'Photos now load only when you scroll to them.',talk:[{by:'imran',t:ago(600),text:'Tried it on my phone. Much quicker.'}]},
 {id:'pr38',no:38,title:'Correct the GST line on the bill page',by:'kiran',rev:'imran',st:'merged',t:ago(4400),files:1,tests:8,about:'The line showed the amount twice.',talk:[]}];

// ---------- learning ----------
// Steps are [icon, heading, sentence]. Videos show each step for a few seconds; PDFs show each as a page.
const STEP=7;
const LESSONS=[
 {id:'bill',kind:'video',title:'Check a bill in four steps',who:['imran','ravi','suresh'],icon:'file-text',prac:'bill',steps:[
  ['file-text','Put three papers side by side','The order says what you agreed. The store entry says what came. The bill says what they want.'],
  ['package','Check the quantity','Pay for what came in, not for what you ordered.'],
  ['wallet','Check the price','Compare each rate with the order. Look at transport too.'],
  ['circle-check-big','Then ask for the yes','Note any gap before you send it, so the person deciding can see it.']],
  q:['You ordered 500 kg and 480 kg came. What should the bill charge for?',['500 kg','480 kg','490 kg'],1,'Pay for what came in. The other 20 kg can be billed when it arrives.']},
 {id:'pr',kind:'pdf',title:'How to review a pull request',who:['kiran'],icon:'git-pull-request',prac:'code',steps:[
  ['book-open','Read the reason first','Know what the change is meant to fix before you read any code.'],
  ['search','Read it line by line','Ask what each line does when the value is empty, zero or very large.'],
  ['list-checks','Look at the tests','A good test fails without the change and passes with it.'],
  ['message-square','Be kind and exact','Name the line, say what goes wrong, and suggest a fix.']],
  q:['What should you read first?',['The code','The reason for the change','The file names'],1,'Without the reason, you cannot tell if the code does the right thing.']},
 {id:'small',kind:'video',title:'Small changes, safer websites',who:['kiran'],icon:'git-merge',steps:[
  ['git-pull-request','One change, one purpose','A small pull request is easier to check, so mistakes are easier to see.'],
  ['list-checks','Let the tests run first','Ask for a review only after they pass.'],
  ['users','Get a second pair of eyes','Someone else will see what you missed.'],
  ['rotate-ccw','Know how to go back','Before you merge, know how to undo it.']],
  q:['Why keep a pull request small?',['It looks tidy','It is easier to check','It runs faster'],1,'Reviewers catch more when there is less to read.']},
 {id:'pack',kind:'video',title:'Pack cartons without gaps',who:['lakshmi','suresh'],icon:'package',prac:'cartons',steps:[
  ['package','Know the carton size','Ours holds 24 jars of 200 g.'],
  ['list-checks','Count before you pack','Divide the jars by 24. Always round up.'],
  ['shield-check','Fill the last carton','If it is not full, use paper so the jars cannot move.'],
  ['truck','Mark part-full cartons','Write the count outside, so nobody opens it to check.']],
  q:['50 jars, 24 in a carton. How many cartons?',['2','3','4'],1,'Two cartons hold 48. The last 2 jars need a third.']},
 {id:'lift',kind:'pdf',title:'Lift without hurting your back',who:['suresh','lakshmi'],icon:'shield-check',steps:[
  ['search','Look before you lift','Is the path clear? Is it too heavy for one person? Then ask for help.'],
  ['user','Bend your knees','Keep your back straight and stand close to the box.'],
  ['package','Hold it close','Carry it against your body, near your waist.'],
  ['repeat','Turn with your feet','Do not twist your back while you hold a load.']],
  q:['A box feels too heavy. What now?',['Lift it fast','Ask for help or use a trolley','Twist to get a better grip'],1,'No order is worth a hurt back.']},
 {id:'quote',kind:'video',title:'Quote a price with a discount',who:['divya','ravi'],icon:'handshake',prac:'quote',steps:[
  ['wallet','Start from the full price','Write the order value before any discount.'],
  ['chart-column','Work it out in rupees','12% sounds small. On a big order it is not.'],
  ['shield-check','Know your limit','Above your limit, ask for a yes before you promise anything.'],
  ['send','Send it in writing','Put the price, the discount and the last date in one message.']],
  q:['A customer wants more discount than you can give. What do you do first?',['Say yes','Ask for approval','Say no'],1,'Ask first. A promise is hard to take back.']},
 {id:'label',kind:'pdf',title:'Check a label before it is printed',who:['asha','lakshmi'],icon:'palette',prac:'label',steps:[
  ['file-text','Keep the brief open','Compare the label with the brief, not with your memory.'],
  ['package','Check every number','Weight, price and dates are the costly mistakes.'],
  ['list-checks','Read the ingredients aloud','You notice a missing word more easily when you hear it.'],
  ['users','Ask someone new','A person who has not seen it before will spot more.']],
  q:['What do you compare the label with?',['Your memory','The brief','The last label'],1,'The brief is what everyone agreed.']},
 {id:'fake',kind:'pdf',title:'Spot a fake bank message',who:[],icon:'shield-check',steps:[
  ['triangle-alert','It is in a hurry','Fake messages push you to act now, before you think.'],
  ['wallet','It changes bank details','Treat any new account number as false until you have checked it.'],
  ['phone','Call a number you already have','Do not use the number in the message.'],
  ['message-square','Tell the team','If you got one, others probably did too.']],
  q:['A supplier emails a new account number. What do you do?',['Pay it','Reply to ask','Call them on the old number'],2,'If the email is fake, a reply goes to the thief.']},
 {id:'chat',kind:'video',title:'Turn a chat into finished work',who:[],icon:'message-circle',steps:[
  ['message-circle','Find the message','Tap the three dots beside it.'],
  ['square-check','Make it a task','Pick who does it. The message stays attached.'],
  ['circle-check-big','Or ask for a yes','Only people who may decide are offered.'],
  ['triangle-alert','Watch Stuck','Work that stops moving shows up there by itself.']],
  q:['Where does stalled work show up?',['News','Stuck','Status'],1,'Open Work, then Stuck.']}];

// ---------- practice ----------
// find: mark every line that is wrong. fill: work out each answer.
const PRACTICE={
 bill:{title:'Find what is wrong with this bill',say:'Click every line where the bill does not match.',type:'find',head:['Item','Agreed','Came in','Billed'],rows:[
  [['Red chilli','500 kg at ₹176','480 kg','480 kg at ₹176'],0,'This line is right. Fewer kilos came, and only those are billed.'],
  [['Cartons','200 at ₹18','200','200 at ₹18'],0,'This line is right. All three match.'],
  [['Packing tape','40 rolls at ₹35','40 rolls','44 rolls at ₹35'],1,'40 rolls came, but 44 are billed. That is ₹140 too much.'],
  [['Transport','₹1,500','Yes','₹1,800'],1,'You agreed ₹1,500. The bill asks for ₹300 more.']]},
 code:{title:'Find the bugs in this change',say:'Click every line that has a bug. The function should add the days, and say "Today" when there are none.',type:'find',mono:1,rows:[
  [['function deliveryDate(orderDay, days) {'],0,'Nothing wrong here.'],
  [['  if (days = 0) return "Today";'],1,'A single = sets days to 0. Use === to compare.'],
  [['  const date = new Date(orderDay);'],0,'Nothing wrong here.'],
  [['  date.setDate(date.getDate() - days);'],1,'This takes days away. The date should move forward, so use +.'],
  [['  return date.toLocaleDateString("en-IN");'],0,'Nothing wrong here.'],
  [['}'],0,'Nothing wrong here.']]},
 label:{title:'Check this label against the brief',say:'The brief: Smoky Chilli, 200 g, ₹130, made of red chilli, rock salt and smoke flavour, best before 12 months. Click every line that is wrong.',type:'find',head:['Part','On the label'],rows:[
  [['Name','Smoky Chilli'],0,'This matches the brief.'],[['Net weight','200 g'],0,'This matches the brief.'],
  [['Price','₹120'],1,'The brief says ₹130.'],[['Ingredients','Red chilli, rock salt'],1,'Smoke flavour is missing.'],
  [['Best before','12 months from packing'],0,'This matches the brief.']]},
 cartons:{title:'How many cartons does each order need?',say:'One carton holds 24 jars. Type the number of cartons to load.',type:'fill',rows:[
  ['Hyderabad, 1,800 jars',75,'1,800 divided by 24 is exactly 75.'],['Vijayawada, 600 jars',25,'600 divided by 24 is exactly 25.'],
  ['Nizam Caterers, 130 jars',6,'Five cartons hold 120. The last 10 jars need a sixth.']]},
 quote:{title:'Work out this quote',say:'Sri Balaji Stores wants 12% off an order of ₹3,20,000. Divya may give up to 10% alone.',type:'fill',rows:[
  ['Discount in rupees',38400,'12% of ₹3,20,000 is ₹38,400.'],['Price after the discount',281600,'₹3,20,000 minus ₹38,400 is ₹2,81,600.'],
  ['Who has to say yes?','Ravi','12% is above Divya\'s limit, so it goes to Ravi.',['Divya','Ravi','Nobody']]]}};

function seed(){
  const now=Date.now(),ago=m=>now-m*60000;
  const S={v:2,away:{},carry:{},qs:[{id:'q1',m:'packingm2',from:'suresh',who:'lakshmi',t:ago(60)}],side:'work',per:personal(ago),boards:structuredClone(BOARD_WHO),topics:{},kept:{},nohide:{},prs:seedPrs(ago),learn:{},prac:{},make:'leads',me:'ravi',look:'auto',seen:{},read:{},drafts:{},n:100,
  asks:[
   {id:'a1',title:'Pay Guntur Chilli Traders',amount:84480,from:'imran',who:'ravi',t:ago(95),app:'tally',status:'wait',chat:'accounts',
    facts:[['Bill','GCT/2231'],['Ordered','500 kg'],['Received','480 kg'],['Billed','480 kg at ₹176']],
    checks:['Bill matches what the store received','No earlier bill has this number'],warn:'20 kg of the order has not arrived. The bill does not charge for it.',
    next:'Imran gets the go-ahead and pays from your bank. No money moves from this app.'},
   {id:'a3',title:'12% discount for Sri Balaji Stores',amount:38400,from:'divya',who:'ravi',t:ago(210),app:'zohocrm',status:'wait',chat:'',
    facts:[['Order value','₹3,20,000'],['Usual discount','8%'],['Asked for','12%'],['Extra cost','₹12,800']],
    checks:['Customer paid the last 6 orders on time'],warn:'Above the 10% that Divya can give without you.',next:'Divya can send the quote.'},
   {id:'a4',title:'Saturday overtime for 6 people',amount:5400,from:'lakshmi',who:'ravi',t:ago(330),app:'sheets',status:'wait',chat:'packing',
    facts:[['Date','Saturday'],['People','6'],['Hours','5 each'],['Rate','₹180 an hour']],checks:['Needed to finish the Hyderabad order'],next:'Lakshmi confirms the shift with the team.'},
   {id:'a2',title:'Publish the Sankranti post',from:'divya',who:'asha',t:ago(140),app:'instagram',status:'wait',chat:'launch',pic:'kites',
    facts:[['Goes to','Instagram'],['Caption','Sankranti sweets need good jaggery. Tell us your family recipe.']],checks:['Caption is under the length limit','Picture size is right'],next:'It goes on Instagram once, at the time Asha picks.'},
   {id:'a5',title:'Travel claim, Hyderabad trip',amount:2150,from:'suresh',who:'imran',t:ago(400),app:'tally',status:'wait',chat:'accounts',
    facts:[['Bus','₹1,300'],['Food','₹850']],checks:['The bus ticket is attached'],bad:'The food bill of ₹850 has no receipt',next:'It is added to this month\'s salary run.'}],
  tasks:[
   {id:'t1',title:'Call Nizam Caterers about their enquiry',who:'divya',st:'todo',t:ago(1560),stuck:'No one has called for 26 hours',app:'zohocrm',chat:''},
   {id:'t2',title:'Book pickup for order 4471',who:'suresh',st:'doing',t:ago(300),stuck:'The courier did not confirm',app:'shiprocket',chat:'packing'},
   {id:'t3',title:'Enter the cumin delivery in stock',who:'suresh',by:'imran',nw:1,st:'todo',t:ago(500),app:'tally',chat:'accounts'},
   {id:'t4',title:'Choose the smoky chilli label',who:'asha',st:'doing',t:ago(900),app:'canva',chat:'launch'},
   {id:'t5',title:'Finish 1,800 jars for Hyderabad',who:'lakshmi',st:'doing',t:ago(700),app:'sheets',chat:'packing'},
   {id:'t6',title:'Call the bank about the card machine',who:'ravi',st:'todo',t:ago(1000),chat:''},
   {id:'t8',title:'Restart the sales data copy to the cloud',who:'kiran',st:'todo',t:ago(190),stuck:'The copy stopped at 11,240 of 18,000 rows',chat:''},
   {id:'t7',title:'Send December stock count',who:'imran',st:'done',t:ago(2000),app:'sheets',chat:'accounts'}],
  posts:[
   {id:'p1',by:'lakshmi',t:ago(48),pic:'jars',text:'Line 2 packed 1,240 turmeric jars before lunch. Our best morning this month.',likes:['ravi','asha','divya','suresh'],
    talk:[{by:'suresh',t:ago(40),text:'Cartons are ready, send them down.'},{by:'divya',t:ago(33),text:'Hyderabad will be happy!'}]},
   {id:'p2',by:'devil',t:ago(95),ask:'a1',text:'Imran needs a yes on this bill. I checked it against the order and the store entry.',likes:[],talk:[]},
   {id:'p3',by:'ravi',t:ago(180),kind:'notice',text:'The factory is closed on Thursday 14 January for Sankranti. Please finish dispatches by Wednesday evening.',ack:['asha','imran','divya'],likes:['lakshmi'],talk:[]},
   {id:'p4',by:'asha',t:ago(240),pic:'labels',kind:'poll',text:'Which pack for smoky chilli?',opts:[['Black and gold',['ravi','divya','imran']],['Cream and orange',['lakshmi']]],likes:['divya'],talk:[]},
   {id:'p5',by:'suresh',t:ago(310),text:'कल सुबह 9 बजे ट्रक आएगा। गेट 2 खाली रखना है।',en:'The truck comes at 9 tomorrow morning. Keep gate 2 clear.',lang:'Hindi',likes:['lakshmi'],talk:[]},
   {id:'p6',by:'divya',t:ago(520),kind:'thanks',to:'suresh',text:'Got the Vijayawada order out the same day. The customer called to say thank you.',likes:['ravi','lakshmi','imran','asha'],talk:[]}],
  stories:[
   {id:'s1',by:'lakshmi',t:ago(50),pic:'jars',text:'Morning shift done. 1,240 jars. Handing over to Meena.'},
   {id:'s2',by:'suresh',t:ago(120),pic:'truck',text:'Vijayawada truck left at 11:20.'},
   {id:'s3',by:'asha',t:ago(260),pic:'labels',text:'Two packs on my desk. Vote in the feed.'},
   {id:'s4',by:'divya',t:ago(380),pic:'kites',text:'Festival orders are up. Keep jaggery in stock.'}],
  chats:[
   {id:'accounts',name:'Bills and stock',icon:'wallet',srv:'acc',sec:'Daily',msgs:[
     {by:'suresh',t:ago(130),text:'Chilli came in. 480 kg, not 500. I have entered it.'},
     {by:'imran',t:ago(100),text:'Thanks. The bill is also for 480, so it matches.'},
     {by:'devil',t:ago(95),text:'I have put the bill in front of Ravi.',ask:'a1'},
     {by:'imran',t:ago(22),text:'Sir, can you check it today? They give us 2% off if we pay by Friday.'}]},
   {id:'packing',name:'Packing floor',icon:'package',srv:'fac',sec:'Floor',msgs:[
     {by:'lakshmi',t:ago(200),text:'రేపటికి 600 మూతలు కావాలి.',en:'We need 600 lids for tomorrow.',lang:'Telugu'},
     {by:'suresh',t:ago(190),text:'I have 450. The rest come at 4 pm.'},
     {by:'suresh',t:ago(60),text:'Which box size for the Hyderabad order?'},
     {by:'lakshmi',t:ago(48),text:'Line 2 is done.',pic:'jars'}]},
   {id:'launch',name:'Smoky chilli launch',icon:'megaphone',srv:'sal',sec:'Launches',msgs:[
     {by:'asha',t:ago(250),text:'Two pack designs are up in the feed. Please vote by 6.'},
     {by:'divya',t:ago(145),text:'I like the black one. Three shops have already asked for it.'}]},
   {id:'guntur',name:'Guntur Chilli Traders',icon:'building-2',srv:'acc',sec:'With partners',part:true,msgs:[
     {by:'farhan',t:ago(170),text:'Truck reached you with 480 kg. The last 20 kg will come on Monday.'},
     {by:'suresh',t:ago(165),text:'Received. Thank you.'}]},
   {id:'hqnews',name:'Notices',icon:'megaphone',srv:'hq',sec:'General',say:['lead'],msgs:[{by:'ravi',t:ago(1700),text:'Welcome. Each team now has its own server. This one is for all of us.'}]},
   {id:'hqtea',name:'Tea break',icon:'message-square',srv:'hq',sec:'General',msgs:[{by:'divya',t:ago(410),text:'Kites on the terrace on the 14th?'},{by:'lakshmi',t:ago(405),text:'Only if I get the good thread.'}]},
   {id:'pay',name:'Salaries',icon:'lock',srv:'acc',sec:'Private',see:['books'],msgs:[{by:'imran',t:ago(820),text:'December salary sheet is ready for you to look at.'}]},
   {id:'machines',name:'Machines and repairs',icon:'settings',srv:'fac',sec:'Floor',msgs:[{by:'lakshmi',t:ago(610),text:'Line 1 sealer is slow again. I have called the mechanic.'}]},
   {id:'leadsroom',name:'New customers',icon:'handshake',srv:'sal',sec:'Selling',msgs:[{by:'divya',t:ago(290),text:'Nizam Caterers want a price for 200 kg a month.'}]},
   {id:'ideas',name:'Ideas',icon:'palette',srv:'lab',sec:'Project',msgs:[{by:'asha',t:ago(980),text:'Three sketches for the gift box. Please be honest.'}]},
   {id:'imran-ravi',who:['imran','ravi'],msgs:[{by:'imran',t:ago(700),text:'GST papers are with our CA. Nothing for you to do.'}]},
   {id:'asha-ravi',who:['asha','ravi'],msgs:[{by:'ravi',t:ago(1500),text:'The new pack looks very good.'},{by:'asha',t:ago(1490),text:'Thank you! Final one tomorrow.'}]},
   {id:'divya-suresh',who:['divya','suresh'],msgs:[{by:'divya',t:ago(530),text:'Vijayawada customer is very happy with you.'}]}],
  servers:[
   {id:'hq',name:'Whole company',icon:'building-2',about:'Everyone at Kaveri Spice Works',apps:[],roles:[LEAD(),BASE()],
    who:{ravi:['lead'],asha:[],imran:[],lakshmi:[],suresh:[],divya:[],kiran:[]}},
   {id:'fac',name:'Factory',icon:'factory',about:'Packing, machines and stores',apps:['tally','sheets'],
    roles:[LEAD(),role('shift','Shift lead','green','post apps notice people tidy'),role('stores','Stores','blue','post apps'),BASE()],
    who:{lakshmi:['shift'],ravi:['lead'],suresh:['stores']}},
   {id:'acc',name:'Buying and accounts',icon:'wallet',about:'Bills, payments and suppliers',apps:['tally','razorpay'],
    roles:[LEAD(),role('books','Accounts team','gold','post apps notice rooms'),role('stores','Stores','blue','post apps'),PARTNER(),BASE('post')],
    who:{ravi:['lead'],imran:['books'],suresh:['stores'],farhan:['partner']}},
   {id:'sal',name:'Sales and brand',icon:'shopping-bag',about:'Customers, launches and posts',apps:['zohocrm','instagram'],
    roles:[LEAD(),role('sales','Sales','violet','post apps notice'),BASE()],who:{asha:['lead'],divya:['sales'],ravi:[]}},
   {id:'lab',name:'Gift box project',icon:'folder',about:'A new Diwali gift box',apps:['canva'],
    roles:[LEAD(),role('helper','Helper','violet','post'),BASE()],who:{asha:['lead'],divya:['helper']}}],
  apps:{},log:[
   {by:'imran',t:ago(95),ask:'a1',text:'Asked Ravi to approve "Pay Guntur Chilli Traders"'},
   {by:'suresh',t:ago(130),text:'Entered 480 kg of chilli as received'},
   {by:'divya',t:ago(210),ask:'a3',text:'Asked Ravi to approve "12% discount for Sri Balaji Stores"'},
   {by:'imran',t:ago(1300),text:'Finished "Send December stock count"'}]};
  APPS.forEach(a=>S.apps[a.id]={on:a.on,read:true,who:['tally','sheets','github'].includes(a.id)?'all':'leads',does:a.does.map(()=>'ask')});
  S.chats.forEach(c=>c.msgs.forEach((m,i)=>m.id=c.id+'m'+i));
  for(const p of STAFF){S.read[p]={};S.seen[p]=[];
    S.chats.forEach(c=>S.read[p][c.id]=ago(p==='ravi'&&(c.id==='accounts'||c.id==='packing')?60:1));}
  return S;
}
