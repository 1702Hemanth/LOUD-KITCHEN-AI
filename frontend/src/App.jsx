import { useEffect, useMemo, useRef, useState } from "react";
import {
  Activity, BarChart3, Bell, ChefHat, CircleDot, Clock3, Command, LayoutDashboard,
  ListChecks, Menu as MenuIcon, Mic, PackageCheck, Radio, RefreshCw, Settings,
  ShieldCheck, Sparkles, UtensilsCrossed, Volume2, X, Plus, Search, Zap,
  Check, ArrowRight, RotateCcw, SlidersHorizontal, Wifi, AlertTriangle, Edit3
} from "lucide-react";
import { Bar, BarChart, CartesianGrid, Cell, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api, wsUrl } from "./api";
import { getAccessToken, mapSupabaseUser, supabase, supabaseConfigured } from "./auth";

const nav = [
  ["overview","Overview",LayoutDashboard], ["orders","Live orders",ListChecks],
  ["stations","Kitchen stations",ChefHat], ["menu","Menu management",UtensilsCrossed],
  ["analytics","Analytics",BarChart3], ["activity","Activity history",Activity],
  ["settings","Settings",Settings]
];
const stationNames = ["Tandoor & Grill","Curry & Main Course","Biryani & Rice","Beverages & Cold"];

function readSettings() {
  try { return JSON.parse(localStorage.getItem("lk-settings")) || { demo:true, ptt:true, tts:true, sla:15 }; }
  catch { return { demo:true, ptt:true, tts:true, sla:15 }; }
}

export default function App() {
  const [session,setSession] = useState(()=>supabaseConfigured ? null : (()=>{try{return JSON.parse(localStorage.getItem("lk-user"))}catch{return null}})());
  const [authReady,setAuthReady] = useState(!supabaseConfigured);
  const [page,setPage] = useState("overview");
  const [orders,setOrders] = useState([]);
  const [analytics,setAnalytics] = useState(null);
  const [stations,setStations] = useState([]);
  const [menu,setMenu] = useState([]);
  const [activity,setActivity] = useState([]);
  const [settings,setSettings] = useState(readSettings);
  const [command,setCommand] = useState("");
  const [interim,setInterim] = useState("");
  const [language,setLanguage] = useState("en-IN");
  const [listening,setListening] = useState(false);
  const [wave,setWave] = useState(new Array(24).fill(8));
  const [toast,setToast] = useState(null);
  const [confirm,setConfirm] = useState(null);
  const [cancelTarget,setCancelTarget] = useState(null);
  const recognitionRef = useRef(null);
  const streamRef = useRef(null);
  const mediaRecorderRef = useRef(null);
  const recordingChunksRef = useRef([]);
  const [recordingSeconds,setRecordingSeconds] = useState(0);
  const [handsFree,setHandsFree] = useState(false);
  const [wakeStatus,setWakeStatus] = useState("off");
  const wakeRecognitionRef = useRef(null);
  const porcupineRef = useRef(null);
  const voiceProcessorRef = useRef(null);
  const [menuEditor,setMenuEditor] = useState(null);
  const audioContextRef = useRef(null);
  const analyserRef = useRef(null);
  const animationRef = useRef(null);

  useEffect(() => { localStorage.setItem("lk-settings", JSON.stringify(settings)); }, [settings]);
  useEffect(() => {
    if (!supabaseConfigured) return undefined;
    let active = true;
    const applySession = authSession => {
      if (!active) return;
      const user = mapSupabaseUser(authSession?.user);
      setSession(user);
      if (user) localStorage.setItem("lk-user", JSON.stringify(user));
      else localStorage.removeItem("lk-user");
      setAuthReady(true);
    };
    supabase.auth.getSession().then(({ data, error }) => {
      if (error) {
        setAuthReady(true);
        return;
      }
      applySession(data.session);
    });
    const { data: { subscription } } = supabase.auth.onAuthStateChange((_event, authSession) => applySession(authSession));
    return () => {
      active = false;
      subscription.unsubscribe();
    };
  }, []);
  const refresh = async () => {
    const [o,a,s,m,h] = await Promise.all([api("/orders"),api("/analytics"),api("/stations"),api("/menu"),api("/activity")]);
    setOrders(o); setAnalytics(a); setStations(s); setMenu(m); setActivity(h);
  };
  useEffect(() => {
    if (!authReady || !session) return undefined;
    refresh().catch(e => showToast(e.message,"error"));
    const ws = new WebSocket(wsUrl);
    ws.onmessage = () => refresh();
    ws.onerror = () => {};
    return () => { ws.close(); stopVoice(); };
  }, [authReady, session?.id]);

  useEffect(() => {
    if (!toast) return;
    const timer = setTimeout(()=>setToast(null), toast.undo ? 8000 : 5000);
    return ()=>clearTimeout(timer);
  }, [toast]);

  const showToast = (message,type="success",undo=null) => setToast({message,type,undo});
  const stopVoice = () => {
    try {
      if (mediaRecorderRef.current?.state==="recording") mediaRecorderRef.current.stop();
      if (mediaRecorderRef.current?.__timer) clearInterval(mediaRecorderRef.current.__timer);
    } catch {}
    try { recognitionRef.current?.stop(); } catch {}
    try { wakeRecognitionRef.current?.stop(); } catch {}
    try { streamRef.current?.getTracks().forEach(t=>t.stop()); } catch {}
    try { audioContextRef.current?.close(); } catch {}
    if (animationRef.current) cancelAnimationFrame(animationRef.current);
    setListening(false); setInterim("");
    if (handsFree) setWakeStatus("armed");
  };

  const stopHandsFree = () => {
    try { wakeRecognitionRef.current?.stop(); } catch {}
    if (voiceProcessorRef.current && porcupineRef.current) {
      voiceProcessorRef.current.unsubscribe(porcupineRef.current);
    }
    try { porcupineRef.current?.release(); } catch {}
    wakeRecognitionRef.current = null;
    voiceProcessorRef.current = null;
    porcupineRef.current = null;
    setHandsFree(false);
    setWakeStatus("off");
  };

  const startHandsFree = async () => {
    if (handsFree) { stopHandsFree(); return; }
    const picovoiceKey = import.meta.env.VITE_PICOVOICE_ACCESS_KEY;
    const picovoiceKeywordPath = import.meta.env.VITE_PICOVOICE_KEYWORD_PATH;
    if (picovoiceKey && picovoiceKeywordPath) {
      try {
        const [{Porcupine},{WebVoiceProcessor}] = await Promise.all([
          import("@picovoice/porcupine-web"),
          import("@picovoice/web-voice-processor")
        ]);
        const keyword = {publicPath:picovoiceKeywordPath,label:"Hey LOUD"};
        const model = import.meta.env.VITE_PICOVOICE_MODEL_PATH ? {publicPath:import.meta.env.VITE_PICOVOICE_MODEL_PATH} : undefined;
        const porcupine = await Porcupine.create(picovoiceKey, keyword, () => {
          setWakeStatus("triggered");
          stopHandsFree();
          speak("Yes chef, I’m listening.");
          window.setTimeout(() => startVoice(), 180);
        }, model);
        await WebVoiceProcessor.subscribe(porcupine);
        porcupineRef.current = porcupine;
        voiceProcessorRef.current = WebVoiceProcessor;
        setHandsFree(true);
        setWakeStatus("armed");
        return;
      } catch (error) {
        showToast(`Dedicated wake-word engine could not start: ${error.message}`,"error");
        setWakeStatus("error");
        return;
      }
    }
    const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!Recognition) {
      showToast("Hands-free wake phrase needs Chrome, Edge, or Brave. Use the microphone button instead.","error");
      setWakeStatus("unsupported");
      return;
    }
    try {
      const permissionStream = await navigator.mediaDevices.getUserMedia({audio:true});
      permissionStream.getTracks().forEach(track=>track.stop());
      const recognition = new Recognition();
      recognition.lang = language;
      recognition.continuous = true;
      recognition.interimResults = true;
      recognition.onstart = () => { setHandsFree(true); setWakeStatus("browser-armed"); };
      recognition.onresult = event => {
        for (let i=event.resultIndex;i<event.results.length;i++) {
          if (!event.results[i].isFinal) continue;
          const text = event.results[i][0].transcript.toLowerCase();
          if (/(hey loud|hey laud|hey load|हे लाउड|హే లౌడ్)/i.test(text)) {
            setWakeStatus("triggered");
            setHandsFree(false);
            wakeRecognitionRef.current = null;
            try { recognition.stop(); } catch {}
            speak("Yes chef, I’m listening.");
            window.setTimeout(() => startVoice(), 180);
            return;
          }
        }
      };
      recognition.onerror = event => {
        setWakeStatus(event.error==="not-allowed"?"permission":"error");
        if (event.error==="not-allowed") showToast("Microphone permission is required for hands-free mode.","error");
      };
      recognition.onend = () => {
        if (handsFree && wakeRecognitionRef.current === recognition && wakeStatus !== "triggered") {
          try { recognition.start(); } catch {}
        }
      };
      wakeRecognitionRef.current = recognition;
      recognition.start();
    } catch (error) {
      setWakeStatus("permission");
      showToast(`Hands-free microphone unavailable: ${error.message}`,"error");
    }
  };

  const startVoice = async () => {
    if (listening) { stopVoice(); return; }
    if (!("webkitSpeechRecognition" in window || "SpeechRecognition" in window)) {
      showToast("Speech recognition is unsupported here. Type a command instead.","error"); return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio:true });
      streamRef.current = stream;
      if (window.MediaRecorder) {
        const recorder = new MediaRecorder(stream);
        mediaRecorderRef.current = recorder;
        recordingChunksRef.current = [];
        recorder.ondataavailable = event => { if (event.data.size) recordingChunksRef.current.push(event.data); };
        recorder.onstop = async () => {
          const blob = new Blob(recordingChunksRef.current,{type:recorder.mimeType||"audio/webm"});
          if (!blob.size) { showToast("Recording was empty. Try holding the microphone longer.","error"); return; }
          const form = new FormData();
          form.append("audio",blob,"kitchen-command.webm");
          form.append("language",language);
          try {
            const token = await getAccessToken();
            const response = await fetch((import.meta.env.VITE_API_URL||"http://127.0.0.1:8001/api")+"/voice/transcribe",{method:"POST",headers:token?{Authorization:`Bearer ${token}`}:{},body:form});
            const payload = await response.json();
            if (!response.ok) showToast(payload.detail||"Cloud transcription unavailable.","error");
            else if (payload.transcript) {
              setCommand(payload.transcript);
              await submitCommand(payload.transcript,true);
            } else showToast(payload.message||"Recording captured.");
          } catch { showToast("Recording upload failed. Check the backend connection.","error"); }
        };
        recorder.start();
        setRecordingSeconds(0);
        const timer=setInterval(()=>setRecordingSeconds(s=>s+1),1000);
        recorder.onstart=()=>{recorder.__timer=timer};
      }
      const context = new (window.AudioContext || window.webkitAudioContext)();
      audioContextRef.current = context;
      const analyser = context.createAnalyser();
      analyser.fftSize = 64;
      context.createMediaStreamSource(stream).connect(analyser);
      analyserRef.current = analyser;
      const data = new Uint8Array(analyser.frequencyBinCount);
      const animate = () => {
        analyser.getByteFrequencyData(data);
        setWave(Array.from(data.slice(0,24),v=>Math.max(8,Math.round(v/255*32))));
        animationRef.current=requestAnimationFrame(animate);
      };
      animate();
      const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
      const recognition = new Recognition();
      recognition.lang = language;
      recognition.continuous = false;
      recognition.interimResults = true;
      recognition.onstart = ()=>setListening(true);
      recognition.onresult = event => {
        let finalText="", interimText="";
        for (let i=event.resultIndex;i<event.results.length;i++) {
          if (event.results[i].isFinal) finalText+=event.results[i][0].transcript;
          else interimText+=event.results[i][0].transcript;
        }
        setInterim(interimText);
        if (finalText) { setCommand(finalText); setInterim(""); submitCommand(finalText,true); }
      };
      recognition.onerror = event => {
        const denied = event.error==="not-allowed" || event.error==="service-not-allowed";
        showToast(denied?"Microphone permission denied. Enable it in browser settings.":"Voice recognition failed. Try text input.","error");
        stopVoice();
      };
      recognition.onend = ()=>stopVoice();
      recognitionRef.current=recognition;
      recognition.start();
    } catch (error) {
      showToast("Microphone unavailable: "+error.message,"error");
      stopVoice();
    }
  };

  const speak = message => {
    if (!settings.tts || !("speechSynthesis" in window)) return;
    window.speechSynthesis.cancel();
    const utterance = new SpeechSynthesisUtterance(message);
    utterance.lang = language;
    utterance.rate = 0.95;
    window.speechSynthesis.speak(utterance);
  };

  const submitCommand = async (text=command,voice=false) => {
    const transcript=text.trim();
    if (!transcript) return;
    try {
      const result=await api("/voice/command",{method:"POST",body:JSON.stringify({transcript,language,confirmed:false,voice_based:voice})});
      if (result.requires_confirmation) { setConfirm({...result,transcript}); return; }
      setCommand(""); setInterim("");
      await refresh();
      if (result.data?.stations) setPage("stations");
      showToast(result.message);
      speak(result.message);
    } catch (error) { showToast(error.message,"error"); }
  };

  const confirmAction = async () => {
    if (!confirm) return;
    try {
      const result=await api("/voice/command",{method:"POST",body:JSON.stringify({transcript:confirm.transcript,language,confirmed:true,voice_based:false})});
      setConfirm(null); await refresh(); showToast(result.message,"success"); speak(result.message);
    } catch (error) { setConfirm(null); showToast(error.message,"error"); }
  };

  const advanceOrder = async order => {
    if (order.status === "READY") {
      return collectOrder(order);
    }
    const targets=order.items.filter(i=>i.status==="PENDING"||i.status==="PREPARING");
    if (!targets.length) return;
    const next=targets.every(i=>i.status==="PREPARING")?"READY":"PREPARING";
    try { for (const item of targets) await api(`/orders/${order.id}/items/${item.id}`,{method:"PATCH",body:JSON.stringify({status:next})}); await refresh(); showToast(next==="READY"?`Order #${order.id} ready for pickup`:`Order #${order.id} moved to preparing`); } catch(e){showToast(e.message,"error");}
  };

  const collectOrder = async order => {
    const targets=order.items.filter(i=>i.status==="READY");
    if (!targets.length) return;
    try {
      for (const item of targets) await api(`/orders/${order.id}/items/${item.id}`,{method:"PATCH",body:JSON.stringify({status:"COMPLETED"})});
      await refresh();
      showToast(`Order #${order.id} collected`);
      speak(`Order ${order.id} successfully collected.`);
    } catch(e) { showToast(e.message,"error"); }
  };

  const bumpOrder = async order => {
    try { for (const item of order.items.filter(i=>i.status==="PREPARING")) await api(`/orders/${order.id}/items/${item.id}`,{method:"PATCH",body:JSON.stringify({status:"READY"})}); await refresh(); showToast(`Order #${order.id} bumped from kitchen`); } catch(e){showToast(e.message,"error");}
  };

  const toggleMenu = async item => {
    try { await api(`/menu/${item.id}/availability`,{method:"PATCH",body:JSON.stringify({available:!item.available})}); await refresh(); showToast(`${item.name} ${item.available?"86'd":"back in stock"}`); } catch(e){showToast(e.message,"error");}
  };

  const cancelTargetAction = async (target, reason) => {
    try {
      const path = target.itemId ? `/orders/${target.orderId}/items/${target.itemId}/cancel` : `/orders/${target.orderId}/cancel`;
      await api(path,{method:"POST",body:JSON.stringify({reason})});
      setCancelTarget(null);
      await refresh();
      showToast(target.itemId ? "Item cancelled and audit logged." : "Order cancelled and audit logged.");
    } catch (error) { showToast(error.message,"error"); }
  };

  const saveMenuItem = async draft => {
    try {
      const method = draft.id ? "PATCH" : "POST";
      const path = draft.id ? `/menu/${draft.id}` : "/menu";
      await api(path,{method,body:JSON.stringify({...draft,price:Number(draft.price),prep_minutes:Number(draft.prep_minutes)})});
      setMenuEditor(null); await refresh(); showToast(draft.id ? `${draft.name} updated` : `${draft.name} added to menu`);
    } catch (error) { showToast(error.message,"error"); }
  };

  const addDemoOrder = async source => {
    try { const order=await api("/demo/order",{method:"POST",body:JSON.stringify({source})}); await refresh(); showToast(`New ${source.toLowerCase()} order #${order.id} received`); } catch(e){showToast(e.message,"error");}
  };

  const resetDemo = async () => {
    try { await api("/demo/reset",{method:"POST"}); await refresh(); showToast("Demo kitchen data restored"); } catch(e){showToast(e.message,"error");}
  };

  const statusCounts = useMemo(()=>{
    if (!analytics) return [];
    return [
      ["Pending",analytics.pending_orders,"#efb45f"],["Preparing",analytics.preparing_orders,"#63b0d8"],
      ["Completed",analytics.completed_orders,"#65c79b"],["Cancelled",analytics.status_breakdown.CANCELLED||0,"#697984"]
    ].map(([name,value,color])=>({name,value,fill:color}));
  },[analytics]);

  const activeCount=orders.filter(o=>!["COMPLETED","CANCELLED"].includes(o.status)).length;
  if (!authReady) return <div className="loading-screen"><div className="loading-orb"/><p>Connecting to staff access…</p></div>;
  if (!session) return <AuthScreen onAuthenticated={(token,user)=>{if(!supabaseConfigured&&token)localStorage.setItem("lk-token",token);localStorage.setItem("lk-user",JSON.stringify(user));setSession(user)}}/>
  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand"><div className="brand-mark"><Radio size={19}/></div><div><strong>LOUD</strong><span>KITCHEN OS</span></div></div>
        <button className={`mode-pill ${settings.demo?"demo":"live"}`} onClick={()=>setSettings(s=>({...s,demo:!s.demo}))}>
          <CircleDot size={11}/>{settings.demo?"DEMO MODE":"LIVE KITCHEN"}<span>{settings.demo?"●":"◉"}</span>
        </button>
        {settings.demo&&<div className="demo-tools"><button onClick={()=>addDemoOrder("ZOMATO")}><Plus size={12}/> Zomato</button><button onClick={()=>addDemoOrder("SWIGGY")}><Plus size={12}/> Swiggy</button><button onClick={()=>addDemoOrder("DINE-IN")}><Plus size={12}/> Dine-in</button></div>}
        <nav>{nav.map(([id,label,Icon])=><button key={id} aria-label={label} title={label} className={page===id?"nav-item active":"nav-item"} onClick={()=>setPage(id)}><Icon size={18}/><span>{label}</span>{id==="orders"&&<em>{activeCount}</em>}</button>)}</nav>
        <div className="sidebar-footer"><ShieldCheck size={15}/><span><b>{session.name}</b><small>{session.role.replaceAll("_"," ").toLower} · 4 stations</small></span><button className="logout" onClick={async()=>{if(supabaseConfigured) await supabase.auth.signOut(); localStorage.removeItem("lk-token");localStorage.removeItem("lk-user");setSession(null)}}>Logout</button></div>
      </aside>
      <main className="main">
        <header><div><p className="eyebrow">{new Date().toLocaleDateString("en-IN",{weekday:"long",day:"numeric",month:"long",year:"numeric"})}</p><h1>{nav.find(n=>n[0]===page)?.[1]}</h1></div><div className="header-actions"><div className="restaurant-status"><span className="live-dot"/> Kitchen live <small>•</small> {stationNames.length} stations</div><button className="icon-btn" onClick={()=>setPage("activity")} aria-label="View activity"><Bell size={18}/></button><div className="avatar" title={`${session.name} · ${session.role}`}>{session.name.split(/\s+/).map(v=>v[0]).join("").slice(0,2).toUpperCase()}</div></div></header>
        <section className="voice-panel">
          <div className="voice-heading"><div className="voice-icon"><Sparkles size={20}/></div><div><div className="section-label">VOICE COMMAND <span className="demo-tag">{settings.demo?"DEMO MODE":"LIVE MODE"}</span></div><h2>Tell the kitchen what to do.</h2></div></div>
          <div className="voice-input">
            <button className={listening?"mic listening":"mic"} onClick={startVoice} aria-label={listening?"Stop listening":"Start voice command"}><Mic size={21}/></button>
            {listening&&<div className="waveform" aria-label="Live audio waveform">{wave.map((h,i)=><i key={i} style={{height:`${h}px`}}/>)}</div>}
            <input value={interim||command} onChange={e=>setCommand(e.target.value)} onKeyDown={e=>e.key==="Enter"&&submitCommand()} placeholder={listening?"Listening…":"Type or speak a kitchen command"} />
            <select value={language} onChange={e=>setLanguage(e.target.value)} aria-label="Voice language"><option value="en-IN">EN</option><option value="hi-IN">HI</option><option value="te-IN">TE</option></select>
            <button className="send-btn" onClick={()=>submitCommand()}><Command size={16}/> Run</button>
          </div>
          <div className="quick-commands">{["Bump order 106","Rush order 105","Show station Biryani","Add two chicken biryanis to order 104"].map(t=><button key={t} onClick={()=>{setCommand(t);}}>“{t}”</button>)}</div>
        </section>
        {page==="overview"&&<Overview analytics={analytics} orders={orders} statusCounts={statusCounts} onNavigate={setPage} advanceOrder={advanceOrder} sla={settings.sla}/>}
        {page==="orders"&&<LiveOrders orders={orders} advanceOrder={advanceOrder} bumpOrder={bumpOrder} collectOrder={collectOrder} onCancel={setCancelTarget}/>}
        {page==="stations"&&<Stations stations={stations} advanceOrder={advanceOrder}/>}
        {page==="menu"&&<MenuPage menu={menu} toggleMenu={toggleMenu} onEdit={setMenuEditor}/>}
        {page==="analytics"&&<Analytics analytics={analytics} activity={activity}/>}
        {page==="activity"&&<ActivityPage activity={activity}/>}
        {page==="settings"&&<SettingsPage settings={settings} setSettings={setSettings} resetDemo={resetDemo} handsFree={handsFree} wakeStatus={wakeStatus} toggleHandsFree={startHandsFree}/>}
      </main>
      {toast&&<div className={`toast ${toast.type||""}`}><Sparkles size={16}/><span>{toast.message}</span>{toast.undo&&<button className="undo" onClick={()=>{toast.undo();setToast(null)}}><RotateCcw size={13}/> Undo</button>}<button className="toast-close" onClick={()=>setToast(null)}><X size={14}/></button></div>}
      {confirm&&<div className="modal-backdrop"><div className="confirm-card"><div className="confirm-icon">!</div><h3>Confirm kitchen action</h3><p>{confirm.message}</p><div className="modal-actions"><button className="secondary-btn" onClick={()=>setConfirm(null)}>Cancel</button><button className="danger-btn" onClick={confirmAction}>Confirm cancellation</button></div></div></div>}
      {cancelTarget&&<CancellationModal target={cancelTarget} onCancel={()=>setCancelTarget(null)} onConfirm={cancelTargetAction}/>}
      {menuEditor&&<MenuEditor value={menuEditor==="new"?null:menuEditor} onCancel={()=>setMenuEditor(null)} onSave={saveMenuItem}/>}
    </div>
  );
}

function StatCards({analytics,sla}) {
  if (!analytics) return null;
  const cards=[["Total orders",analytics.total_orders,PackageCheck,"persisted tickets"],["Pending",analytics.pending_orders,Clock3,"awaiting prep"],["Preparing",analytics.preparing_orders,ChefHat,"on the line"],[`Delayed >${sla}m`,analytics.delayed_items,Bell,"requires action"]];
  return <div className="stats-grid">{cards.map(([label,value,Icon,note])=><div className="stat-card" key={label}><div className="stat-top"><span>{label}</span><Icon size={16}/></div><strong>{value}</strong><small>{note}</small></div>)}</div>;
}

function elapsed(created) { return Math.max(0,Math.floor((Date.now()-new Date(created).getTime())/60000)); }
function Timer({created,sla=15}) { const [now,setNow]=useState(0); useEffect(()=>{const id=setInterval(()=>setNow(v=>v+1),1000);return()=>clearInterval(id)},[]); const mins=elapsed(created); return <span className={`timer ${mins>=sla?"red":mins>=10?"amber":""}`}>{mins}:{String(Math.floor((Date.now()-new Date(created).getTime())/1000)%60).padStart(2,"0")}</span>; }

function Overview({analytics,orders,statusCounts,onNavigate,advanceOrder,sla}) {
  if (!analytics) return <div className="loading">Loading kitchen data…</div>;
  const active=orders.filter(o=>!["COMPLETED","CANCELLED"].includes(o.status)).slice(0,6);
  return <>
    <StatCards analytics={analytics} sla={sla}/>
    <KitchenScene stations={analytics.station_workload} orders={orders}/>
    <div className="content-grid">
      <div className="panel orders-panel"><div className="panel-head"><div><div className="section-label">LIVE QUEUE</div><h2>Orders needing attention</h2></div><button className="text-btn" onClick={()=>onNavigate("orders")}>View all <ArrowRight size={13}/></button></div>
        {active.map(o=><div className="order-row" key={o.id}><button className="order-number" onClick={()=>onNavigate("orders")}><strong>#{o.id}</strong><span>{o.customer_ref}</span></button><div className="order-items">{o.items.filter(i=>i.status!=="CANCELLED").map(i=><span key={i.id}>{i.quantity}× {i.name}</span>)}</div><span className={`priority ${o.priority==="URGENT"?"urgent":"normal"}`}>{o.priority==="URGENT"?"RUSH":o.priority}</span><button className={`status-button ${o.status.toLowerCase()}`} onClick={()=>advanceOrder(o)}>{o.status==="PENDING"?"Start":o.status==="PREPARING"?"Ready":o.status}</button><Timer created={o.created_at} sla={sla}/></div>)}
      </div>
      <div className="panel chart-panel"><div className="panel-head"><div><div className="section-label">TODAY'S FLOW</div><h2>Order status</h2></div></div><div className="chart-wrap"><ResponsiveContainer width="100%" height={190}><PieChart><Pie data={statusCounts} dataKey="value" innerRadius={58} outerRadius={82} paddingAngle={4}>{statusCounts.map(s=><Cell key={s.name} fill={s.fill}/>)}</Pie><Tooltip contentStyle={{background:"#202c33",border:"1px solid #36504a",borderRadius:8}}/></PieChart></ResponsiveContainer></div><div className="legend">{statusCounts.map(s=><span key={s.name}><i style={{background:s.fill}}/>{s.name}<b>{s.value}</b></span>)}</div></div>
    </div>
  </>;
}

function LiveOrders({orders,advanceOrder,bumpOrder,collectOrder,onCancel}) {
  const [filter,setFilter]=useState("ALL");
  const groups=[["PENDING","Pending"],["PREPARING","Preparing"],["READY","Ready for pickup"],["COMPLETED","Collected"]];
  const filtered=orders.filter(o=>filter==="ALL"||o.customer_ref.toUpperCase().includes(filter));
  return <div><div className="board-toolbar"><span className="section-label">KITCHEN DISPLAY SYSTEM</span><div className="filters">{["ALL","DINE-IN","ZOMATO","SWIGGY"].map(f=><button key={f} className={filter===f?"active":""} onClick={()=>setFilter(f)}>{f}</button>)}</div></div><div className="kds-grid">{groups.map(([status,label])=>{const group=filtered.filter(o=>o.status===status);return <div className="kds-column" key={status}><div className="kds-head"><h2>{label}</h2><span>{group.length}</span></div>{group.map(o=><article className={`ticket ${o.priority==="URGENT"?"rush":""}`} key={o.id}><div className="ticket-head"><strong>#{o.id}</strong><Timer created={o.created_at}/></div><small>{o.customer_ref}</small><div className="ticket-items">{o.items.filter(i=>i.status!=="CANCELLED").map(i=><div key={i.id}><b>{i.quantity}×</b><span>{i.name}</span><button className="item-cancel" onClick={()=>onCancel({orderId:o.id,itemId:i.id,itemName:i.name})} aria-label={`Cancel ${i.name}`}>×</button></div>)}</div><div className="ticket-actions">{status!=="COMPLETED"&&<button className="bump" onClick={()=>status==="READY"?collectOrder(o):status==="PREPARING"?bumpOrder(o):advanceOrder(o)}>{status==="PENDING"?"Start prep":status==="PREPARING"?"Mark ready":"Collected"}<ArrowRight size={15}/></button>}{status!=="COMPLETED"&&<button className="ticket-cancel" onClick={()=>onCancel({orderId:o.id,orderName:`Order #${o.id}`})}>Cancel order</button>}</div></article>)}</div>})}</div></div>;
}

function Stations({stations,advanceOrder}) {
  return <div className="station-grid">{stations.map(s=>{const load=Math.min(100,s.active_items*18);return <div className="panel station-card" key={s.name}><div className="station-title"><div className="station-avatar"><ChefHat size={17}/></div><div><h2>{s.name}</h2><span>{s.active_items} active items</span></div><span className="station-live"><span className="live-dot"/> Live</span></div><div className="load"><div><span>Chef load</span><b>{load}%</b></div><i><span style={{width:`${load}%`}}/></i></div><div className="station-items">{s.items.map(i=><div className="station-item" key={`${i.order_id}-${i.name}`}><button onClick={()=>advanceOrder({id:i.order_id,items:[i]})} aria-label={`Advance ${i.name}`}><Check size={15}/></button><div><strong>#{i.order_id} · {i.name}</strong><small>{i.quantity} portion{i.quantity>1?"s":""}</small></div><span className={`status ${i.status.toLowerCase()}`}>{i.status}</span></div>)}</div></div>})}</div>;
}

function MenuPage({menu,toggleMenu,onEdit}) {
  const [search,setSearch]=useState("");
  const filtered=menu.filter(i=>i.name.toLowerCase().includes(search.toLowerCase())||i.category.toLowerCase().includes(search.toLowerCase()));
  return <div className="panel full-panel"><div className="panel-head"><div><div className="section-label">MENU CATALOG</div><h2>{menu.length} dishes · {stationNames.length} stations</h2></div><div className="menu-actions"><label className="search"><Search size={15}/><input value={search} onChange={e=>setSearch(e.target.value)} placeholder="Search menu"/></label><button className="add-btn" onClick={()=>onEdit("new")}><Plus size={14}/> Add item</button></div></div><div className="menu-grid">{filtered.map(i=><div className="menu-card" key={i.id}><div className="menu-card-top"><span className="category">{i.category}</span><div className="menu-card-actions"><button className={i.available?"stock":"out"} onClick={()=>toggleMenu(i)}>{i.available?<><span/>In stock</>:<><span/>86'd</>}</button><button className="edit-btn" onClick={()=>onEdit(i)} aria-label={`Edit ${i.name}`}><Edit3 size={12}/></button></div></div><h3>{i.name}</h3><div className="menu-meta"><b>₹{i.price}</b><span><Clock3 size={13}/>{i.prep_minutes} min</span></div><small>{i.station}</small></div>)}</div></div>;
}

function Analytics({analytics,activity}) {
  if(!analytics)return null;
  const stationData=Object.entries(analytics.station_workload).map(([name,value])=>({name:name.replace(" & "," "),value}));
  const voiceCount=activity.filter(a=>a.voice_based).length;
  const manualCount=activity.length-voiceCount;
  return <div className="analytics-grid"><div className="panel chart-panel"><div className="section-label">STATION BOTTLENECK</div><h2>Active work by station</h2><ResponsiveContainer width="100%" height={280}><BarChart data={stationData}><CartesianGrid strokeDasharray="3 3" stroke="#2a3941"/><XAxis dataKey="name" stroke="#92a19d" fontSize={10}/><YAxis stroke="#92a19d" fontSize={10}/><Tooltip contentStyle={{background:"#202c33",border:"1px solid #36504a"}}/><Bar dataKey="value" fill="#70caa1" radius={[5,5,0,0]}/></BarChart></ResponsiveContainer></div><div className="panel insight-panel"><div className="section-label">KITCHEN PULSE</div><h2>Performance</h2>{[["Average prep time",`${analytics.average_prep_minutes} min`],["Delayed items",analytics.delayed_items],["Completed tickets",analytics.completed_orders],["Voice commands",voiceCount],["Manual actions",manualCount]].map(([l,v])=><div className="insight-row" key={l}><span>{l}</span><b>{v}</b></div>)}</div></div>;
}

function ActivityPage({activity}) {
  return <div className="panel full-panel"><div className="panel-head"><div><div className="section-label">AUDIT TRAIL</div><h2>Command history</h2></div><Activity size={18}/></div><div className="activity-list">{activity.map(a=><div className="activity-row" key={a.id}><div className="activity-icon"><Command size={15}/></div><div><strong>{a.transcript||a.result}</strong><span>{a.action} · {a.voice_based?"Voice":"Manual"} · confidence 0.88</span></div><time>{new Date(a.created_at).toLocaleTimeString([],{hour:"2-digit",minute:"2-digit",second:"2-digit"})}</time></div>)}</div></div>;
}

function KitchenScene({stations,orders}) {
  const stationCards=stationNames.map(name=>({name,load:stations?.[name]||0,orders:orders.filter(order=>order.items.some(item=>item.station===name&&["PENDING","PREPARING"].includes(item.status))).length}));
  return <section className="kitchen-scene panel"><div className="scene-copy"><div className="section-label">SPATIAL KITCHEN MAP</div><h2>Every station, one pulse.</h2><p>Live workload from persisted tickets. Active orders glow at the station they belong to.</p><div className="scene-key"><span><i className="key-live"/>Active work</span><span><i className="key-idle"/>Clear</span></div></div><div className="scene-floor">{stationCards.map((station,index)=><div className={`scene-station ${station.load?"busy":""}`} key={station.name} style={{"--station-index":index}}><div className="station-beacon"><span/></div><strong>{station.name.split(" & ")[0]}</strong><small>{station.load} active · {station.orders} tickets</small><div className="scene-load"><span style={{width:`${Math.min(100,station.load*18)}%`}}/></div></div>)}</div></section>;
}

function MenuEditor({value,onCancel,onSave}) {
  const [draft,setDraft]=useState(value||{name:"",category:"CURRIES",price:180,station:"Curry & Main Course",prep_minutes:15,aliases:""});
  const update=(field,next)=>setDraft(current=>({...current,[field]:next}));
  return <div className="modal-backdrop"><form className="confirm-card menu-editor" onSubmit={event=>{event.preventDefault();onSave(draft)}}><div className="section-label">MENU CATALOG</div><h3>{value?"Edit menu item":"Add menu item"}</h3><div className="editor-grid"><label>Name<input value={draft.name} onChange={e=>update("name",e.target.value)} required/></label><label>Category<input value={draft.category} onChange={e=>update("category",e.target.value)} required/></label><label>Price (₹)<input type="number" min="1" value={draft.price} onChange={e=>update("price",e.target.value)} required/></label><label>Prep minutes<input type="number" min="1" value={draft.prep_minutes} onChange={e=>update("prep_minutes",e.target.value)} required/></label><label className="editor-wide">Station<select value={draft.station} onChange={e=>update("station",e.target.value)}>{stationNames.map(station=><option key={station}>{station}</option>)}</select></label><label className="editor-wide">Voice aliases<input value={draft.aliases||""} onChange={e=>update("aliases",e.target.value)} placeholder="comma separated aliases"/></label></div><div className="modal-actions"><button type="button" className="secondary-btn" onClick={onCancel}>Cancel</button><button className="auth-submit editor-submit" type="submit">{value?"Save changes":"Add to menu"}<ArrowRight size={15}/></button></div></form></div>;
}

function CancellationModal({target,onCancel,onConfirm}) {
  const [reason,setReason]=useState("");
  const label=target.itemId?`Cancel ${target.itemName} from order #${target.orderId}`:`Cancel ${target.orderName}`;
  return <div className="modal-backdrop"><form className="confirm-card" onSubmit={event=>{event.preventDefault();if(reason.trim())onConfirm(target,reason.trim())}}><div className="confirm-icon">!</div><h3>{label}?</h3><p>This action is persisted in the activity history and cannot be undone.</p><label className="cancel-reason">Reason<input autoFocus value={reason} onChange={event=>setReason(event.target.value)} placeholder="Customer request, stock issue…" required minLength={2}/></label><div className="modal-actions"><button type="button" className="secondary-btn" onClick={onCancel}>Keep it</button><button type="submit" className="danger-btn">Confirm cancellation</button></div></form></div>;
}

function SettingsPage({settings,setSettings,resetDemo,handsFree,wakeStatus,toggleHandsFree}) {
  const statusLabel={off:"Off",armed:"Dedicated engine armed","browser-armed":"Browser wake fallback armed",triggered:"Wake phrase detected",permission:"Microphone permission needed",unsupported:"Browser unsupported",error:"Engine needs recovery"}[wakeStatus]||wakeStatus;
  return <div className="settings-grid"><div className="panel setting-card voice-setting"><div className="setting-icon"><Mic size={21}/></div><h2>Hands-free wake word</h2><p>Keep this tab active and say <b>“Hey LOUD”</b>. Add a Picovoice custom model for local dedicated detection; otherwise the browser fallback is clearly labelled.</p><div className={`wake-status ${handsFree?"active":""}`}><span className="live-dot"/>{statusLabel}</div><button className={handsFree?"secondary-btn active-setting":"secondary-btn"} onClick={toggleHandsFree}>{handsFree?"Disable hands-free":"Enable hands-free"}</button></div><div className="panel setting-card"><Volume2 size={21}/><h2>Audio feedback</h2><p>Read validated action confirmations aloud after each successful command.</p><label className="toggle-row"><span>Speech synthesis</span><button className={settings.tts?"toggle on":"toggle"} onClick={()=>setSettings(s=>({...s,tts:!s.tts}))}><i/></button></label></div><div className="panel setting-card"><SlidersHorizontal size={21}/><h2>SLA delay threshold</h2><p>Items older than this threshold appear delayed across all views.</p><input className="range" type="range" min="5" max="30" value={settings.sla} onChange={e=>setSettings(s=>({...s,sla:Number(e.target.value)}))}/><b>{settings.sla} minutes</b></div><div className="panel setting-card reset-card"><RotateCcw size={21}/><h2>Demo data</h2><p>Restore the original menu, tickets, stations, and audit state.</p><button className="secondary-btn" onClick={resetDemo}>Reset Demo Data</button></div></div>;
}

function AuthScreen({onAuthenticated}) {
  const [mode,setMode]=useState("login");
  const [name,setName]=useState("");
  const [email,setEmail]=useState("");
  const [password,setPassword]=useState("");
  const [role,setRole]=useState("STATION_COOK");
  const [error,setError]=useState("");
  const [busy,setBusy]=useState(false);
  const submit=async event=>{
    event.preventDefault(); setBusy(true); setError("");
    try{
      if (supabaseConfigured) {
        const result = mode==="login"
          ? await supabase.auth.signInWithPassword({email:email.trim(),password})
          : await supabase.auth.signUp({email:email.trim(),password,options:{data:{name:name.trim(),role}}});
        if (result.error) throw new Error(result.error.message);
        if (!result.data.session) {
          setError("Account created. Check your email to confirm access, then sign in.");
          return;
        }
        onAuthenticated(result.data.session.access_token,mapSupabaseUser(result.data.user));
        return;
      }
      const path=mode==="login"?"/auth/login":"/auth/signup";
      const body=mode==="login"?{email,password}:{name,email,password,role};
      const result=await api(path,{method:"POST",body:JSON.stringify(body)});
      onAuthenticated(result.token,result.user);
    }catch(e){setError(e.message)}
    finally{setBusy(false)}
  };
  return <div className="auth-shell"><aside className="auth-story"><div className="brand auth-brand"><div className="brand-mark"><Radio size={20}/></div><div><strong>LOUD</strong><span>KITCHEN OS</span></div></div><div><p className="auth-kicker">THE KITCHEN OPERATING SYSTEM</p><h1>Every order.<br/>Every station.<br/><em>One clear voice.</em></h1><div className="auth-proof"><span><b>4</b> kitchen stations</span><span><b>3</b> Indian languages</span><span><b>01</b> real-time queue</span></div></div></aside><main className="auth-card-wrap"><form className="auth-card" onSubmit={submit}><div className="auth-card-head"><p>LOUD / STAFF ACCESS</p><h2>{mode==="login"?"Welcome back":"Create staff account"}</h2></div>{mode==="signup"&&<label>Full name<input value={name} onChange={e=>setName(e.target.value)} required placeholder="Aarav Sharma"/></label>}<label>Email address<input type="email" value={email} onChange={e=>setEmail(e.target.value)} required placeholder="chef@loud.kitchen"/></label><label>Password<input type="password" value={password} onChange={e=>setPassword(e.target.value)} required placeholder="Minimum 8 characters"/></label>{mode==="signup"&&<label>Role<select value={role} onChange={e=>setRole(e.target.value)}><option value="STATION_COOK">Station Cook</option><option value="KITCHEN_MANAGER">Kitchen Manager</option><option value="HEAD_CHEF">Head Chef</option></select></label>}{error&&<div className="auth-error">{error}</div>}<button className="auth-submit" disabled={busy}>{busy?"Working…":mode==="login"?"Enter the kitchen":"Create account"}<ArrowRight size={16}/></button><button type="button" className="auth-switch" onClick={()=>{setMode(mode==="login"?"signup":"login");setError("")}}>{mode==="login"?"Create a controlled staff account":"Already registered? Sign in"}</button></form></main></div>;
}
