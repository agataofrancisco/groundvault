"use client";

import { Component } from "react";

// Um dado inesperado não derruba o ecrã inteiro: a página mostra uma mensagem e pode tentar de novo.
export default class ErrorBoundary extends Component {
  constructor(props) {
    super(props);
    this.state = { failed: false };
    this.retry = this.retry.bind(this);
  }

  static getDerivedStateFromError() {
    return { failed: true };
  }

  retry() {
    this.setState({ failed: false });
  }

  render() {
    if (this.state.failed) {
      return (
        <section className="card" role="alert">
          <h2>Não foi possível mostrar esta página</h2>
          <p>Os dados recebidos não puderam ser apresentados. Tente de novo.</p>
          <button type="button" onClick={this.retry}>Tentar de novo</button>
        </section>
      );
    }
    return this.props.children;
  }
}
