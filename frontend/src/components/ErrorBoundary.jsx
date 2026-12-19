import React from 'react';
import { AlertTriangle, RotateCcw } from 'lucide-react';
import '../screens/Dashboard.css';

export default class ErrorBoundary extends React.Component {
  constructor(props) {
    super(props);
    this.state = { hasError: false, message: '' };
  }

  static getDerivedStateFromError(error) {
    return {
      hasError: true,
      message: error?.message || 'Unexpected rendering error.',
    };
  }

  handleReset = () => {
    this.setState({ hasError: false, message: '' });
    if (typeof this.props.onReset === 'function') {
      this.props.onReset();
    }
  };

  render() {
    if (this.state.hasError) {
      return (
        <div className="fog-dash-page">
          <div className="fog-dash-frame">
            <div className="fog-card fog-card-amber">
              <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                <AlertTriangle size={18} color="#b45309" />
                <span className="fog-leg-label-amber">RECOVERY MODE</span>
              </div>
              <h2 className="fog-card-title" style={{ marginTop: 10 }}>
                Screen hit a snag
              </h2>
              <p className="fog-card-sub">{this.state.message}</p>
              <div className="fog-leg2-footer" style={{ marginTop: 16 }}>
                <button
                  type="button"
                  onClick={this.handleReset}
                  className="fog-btn-blue"
                  style={{ width: '100%' }}
                >
                  <RotateCcw size={15} />
                  <span>Reload journey view</span>
                </button>
              </div>
            </div>
          </div>
        </div>
      );
    }

    return this.props.children;
  }
}
