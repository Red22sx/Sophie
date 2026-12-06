import NewForm from "../components/NewForm";

export default function NewInvestigation() {
  return (
    <div className="stack">
      <h1>Nova investigação</h1>
      <p className="muted">Descreva as pistas em texto. Imagens e documentos poderão ser anexados na aba Arquivos quando o envio estiver disponível.</p>
      <NewForm />
    </div>
  );
}
