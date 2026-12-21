import { useState } from 'react'
import { ArrowRight, ArrowUpRight, ScanLine, MessagesSquare, ChartSpline, Info, Plus, Menu, X, ChevronDown } from 'lucide-react'
import { Link } from 'react-router-dom'
import Brand from '../components/Brand'
import liver from '../assets/liver.webp'
import { useAuth } from '../hooks/useAuth'

const services = [
  { title: 'Liver screening', icon: ScanLine, path: 'screening/new', text: 'Review your risk factors with a health questionnaire and an optional CT or MRI scan.' },
  { title: 'What-if simulator', icon: ChartSpline, path: 'whatif', text: 'Change lifestyle factors in a saved screening to see how they affect your estimated risk.' },
  { title: 'Health assistant', icon: MessagesSquare, path: 'chatbot', text: 'Ask questions about liver health and prepare for a conversation with your clinician.' },
]
const steps = [
  ['Create your account', 'Sign up to keep your screenings together. Check Payments for membership details.'],
  ['Complete a screening', 'Answer questions about your health and lifestyle. If you have a supported scan, you can add it here.'],
  ['Review your results', 'Find your risk estimate and any imaging findings in your history. Discuss them with a clinician.'],
]
const questions = [
  ['Do I need a scan to start?', 'No. You can skip the scan and complete the health questionnaire on its own.'],
  ['How does membership work?', 'Sign in and open Payments to see current access and pricing. If a monthly plan is active, follow the transfer instructions and submit a receipt for review. Each approval adds one month.'],
  ['Who can see my information?', 'You and authorized administrators can access your saved profile, screening results and payment records.'],
  ['Can a screening diagnose liver disease?', 'No. HepatoCare AI is a research tool. Only a qualified clinician can interpret the findings in the context of your health.'],
]
export default function Home() {
  const { session } = useAuth()
  const [open, setOpen] = useState(false)
  return <div className="landing" id="home">
    <header className="site-head"><div className="wrap">
      <Brand/>
      <nav aria-label="Main" className={open?'expanded':''} onClick={()=>setOpen(false)}>
        <a href="#home">Home</a><a href="#services">Services</a><a href="#how">How it works</a><a href="#faq">FAQ</a>
      </nav>
      <div className="flex items-center gap-3 sm:gap-6">
        {!session && <Link className="login-link" to="/auth">Sign in</Link>}
        <Link className="primary compact" to={session ? '/dashboard' : '/auth?signup'}>{session ? 'Dashboard' : 'Sign up'}<ArrowRight size={16}/></Link>
        <button aria-label="Toggle navigation" aria-expanded={open} className="md:hidden" onClick={()=>setOpen(!open)}>{open?<X/>:<Menu/>}</button>
      </div>
    </div></header>
    <main>
      <section className="hero">
        <div className="wrap">
          <div className="hero-copy">
            <p className="eyebrow">AI-assisted liver screening</p>
            <h1>A clearer view of<br/>your <em>liver health.</em></h1>
            <p className="intro">Explore your risk factors, review scan findings and track your liver health over time, all in one place.</p>
            <div className="hero-actions">
              <Link to="/dashboard/screening/new" className="primary">Start screening <ArrowRight size={19}/></Link>
              <a className="secondary" href="#how">How it works <ChevronDown size={17}/></a>
            </div>
            <p className="note"><Info size={15}/>For research use only. Review results with a clinician.</p>
          </div>
          <div className="visual" aria-hidden="true">
            <svg viewBox="0 0 680 540" fill="none" stroke="currentColor">
              <circle cx="340" cy="270" r="255" strokeDasharray="3 7"/>
              <circle cx="340" cy="270" r="224"/><circle cx="340" cy="270" r="192" strokeDasharray="1 6" strokeWidth="4"/>
              <path d="M62 145v-33h33m490 0h33v33M62 395v33h33m490 0h33v-33" strokeWidth="2.5"/>
              {[ [204,92],[522,401],[128,341],[530,151] ].map(([x,y])=><g key={x}><circle cx={x} cy={y} r="10" fill="#00aab6" opacity=".2"/><circle cx={x} cy={y} r="5" fill="#00a4af" stroke="white" strokeWidth="2"/></g>)}
            </svg>
            <img src={liver} alt="" fetchPriority="high"/>
          </div>
        </div>
      </section>
      <section id="services" className="wrap block-section">
        <p className="eyebrow">Our services</p><h2>Tools for your liver health</h2>
        <div className="service-grid">{services.map(({title, icon:Icon, path, text}) =>
          <Link key={path} to={'/dashboard/'+path}>
            <div className="flex items-center justify-between"><span><Icon size={25}/></span><ArrowUpRight size={21}/></div>
            <h3>{title}</h3><p>{text}</p>
          </Link>)}</div>
      </section>
      <section id="how"><div className="wrap block-section">
        <p className="eyebrow">Getting started</p><h2>How it works</h2>
        <div className="service-grid">{steps.map(([title, text],i)=><article key={title}><b>0{i+1}</b><h3>{title}</h3><p>{text}</p></article>)}</div>
      </div></section>
      <section id="faq" className="wrap block-section">
        <div><p className="eyebrow">FAQ</p><h2>Common questions</h2></div>
        <div>{questions.map(([q,a])=><details key={q}><summary>{q}<Plus size={19}/></summary><p>{a}</p></details>)}</div>
      </section>
    </main>
    <footer><div className="wrap"><Brand/><a href="#home">Back to top ↑</a><Link to="/admin">Administrator sign in</Link></div></footer>
  </div>
}