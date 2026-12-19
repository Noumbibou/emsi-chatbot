import 'package:flutter/material.dart';

import '../models/dashboard_models.dart';
import '../services/chat_api.dart';

class DashboardPage extends StatefulWidget {
  DashboardPage({super.key, ChatApi? api}) : _api = api ?? ChatApi();

  final ChatApi _api;

  @override
  State<DashboardPage> createState() => _DashboardPageState();
}

class _DashboardPageState extends State<DashboardPage> {
  DashboardMetrics? _metrics;
  EvaluationReport? _report;
  bool _loadingMetrics = true;
  bool _loadingReport = true;
  bool _runningEvaluation = false;
  String? _metricsError;
  String? _reportError;

  @override
  void initState() {
    super.initState();
    _refresh();
  }

  Future<void> _refresh() async {
    await Future.wait([_loadMetrics(), _loadReport()]);
  }

  Future<void> _loadMetrics() async {
    setState(() {
      _loadingMetrics = true;
      _metricsError = null;
    });
    try {
      final metrics = await widget._api.loadDashboardMetrics();
      if (!mounted) return;
      setState(() {
        _metrics = metrics;
        _loadingMetrics = false;
      });
    } catch (error) {
      if (!mounted) return;
      setState(() {
        _metricsError = error.toString();
        _loadingMetrics = false;
      });
    }
  }

  Future<void> _loadReport() async {
    setState(() {
      _loadingReport = true;
      _reportError = null;
    });
    try {
      final report = await widget._api.loadLatestEvaluation();
      if (!mounted) return;
      setState(() {
        _report = report;
        _loadingReport = false;
      });
    } catch (error) {
      if (!mounted) return;
      setState(() {
        _reportError = error.toString();
        _loadingReport = false;
      });
    }
  }

  Future<void> _runEvaluation() async {
    setState(() {
      _runningEvaluation = true;
      _reportError = null;
    });
    try {
      final report = await widget._api.runEvaluation();
      if (!mounted) return;
      setState(() {
        _report = report;
        _loadingReport = false;
        _runningEvaluation = false;
      });
    } catch (error) {
      if (!mounted) return;
      setState(() {
        _reportError = error.toString();
        _runningEvaluation = false;
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      backgroundColor: const Color(0xFFF3F8F8),
      appBar: AppBar(
        title: const Text('Tableau de bord'),
        actions: [
          IconButton(
            tooltip: 'Actualiser',
            onPressed: _refresh,
            icon: const Icon(Icons.refresh_rounded),
          ),
        ],
      ),
      body: RefreshIndicator(
        onRefresh: _refresh,
        child: ListView(
          padding: const EdgeInsets.all(20),
          children: [
            Center(
              child: ConstrainedBox(
                constraints: const BoxConstraints(maxWidth: 1080),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    _buildWelcomeCard(),
                    const SizedBox(height: 22),
                    _buildSectionTitle(
                      'Consommation du chatbot',
                      'Vos requêtes Flutter · ${_metrics?.periodDays ?? 30} derniers jours',
                    ),
                    const SizedBox(height: 12),
                    _buildUsageSection(),
                    const SizedBox(height: 28),
                    _buildEvaluationSection(),
                    const SizedBox(height: 28),
                    const Text(
                      'Les métriques de consommation commencent à être '
                      'collectées dès l’activation du tableau de bord. '
                      'Le benchmark mesure le retrieval documentaire, pas '
                      'la qualité de chaque réponse générée.',
                      style: TextStyle(
                        color: Color(0xFF72838B),
                        height: 1.45,
                        fontSize: 12,
                      ),
                      textAlign: TextAlign.center,
                    ),
                    const SizedBox(height: 12),
                  ],
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }

  Widget _buildWelcomeCard() {
    return Container(
      padding: const EdgeInsets.all(24),
      decoration: BoxDecoration(
        gradient: const LinearGradient(
          begin: Alignment.topLeft,
          end: Alignment.bottomRight,
          colors: [Color(0xFF087F71), Color(0xFF064B50)],
        ),
        borderRadius: BorderRadius.circular(26),
        boxShadow: [
          BoxShadow(
            color: const Color(0xFF075C56).withValues(alpha: 0.18),
            blurRadius: 22,
            offset: const Offset(0, 10),
          ),
        ],
      ),
      child: Row(
        children: [
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  'ESPACE PILOTAGE',
                  style: TextStyle(
                    color: Colors.white.withValues(alpha: 0.72),
                    letterSpacing: 1.5,
                    fontSize: 11,
                    fontWeight: FontWeight.w800,
                  ),
                ),
                const SizedBox(height: 10),
                const Text(
                  'Votre agent, en un coup d’œil',
                  style: TextStyle(
                    color: Colors.white,
                    fontWeight: FontWeight.w800,
                    fontSize: 22,
                    height: 1.15,
                  ),
                ),
                const SizedBox(height: 8),
                Text(
                  'Suivez votre consommation et vérifiez la qualité '
                  'du moteur de recherche.',
                  style: TextStyle(
                    color: Colors.white.withValues(alpha: 0.82),
                    height: 1.4,
                    fontSize: 13,
                  ),
                ),
              ],
            ),
          ),
          const SizedBox(width: 14),
          Container(
            width: 54,
            height: 54,
            decoration: BoxDecoration(
              color: Colors.white.withValues(alpha: 0.14),
              borderRadius: BorderRadius.circular(18),
            ),
            child: const Icon(
              Icons.insights_rounded,
              color: Color(0xFFC9F3E4),
              size: 29,
            ),
          ),
        ],
      ),
    );
  }

  Widget _buildSectionTitle(String title, String subtitle) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(
          title,
          style: const TextStyle(
            color: Color(0xFF17323B),
            fontSize: 18,
            fontWeight: FontWeight.w800,
          ),
        ),
        const SizedBox(height: 4),
        Text(
          subtitle,
          style: const TextStyle(color: Color(0xFF71818A), fontSize: 13),
        ),
      ],
    );
  }

  Widget _buildUsageSection() {
    if (_loadingMetrics && _metrics == null) {
      return const _LoadingCard(label: 'Chargement des métriques…');
    }
    if (_metricsError != null && _metrics == null) {
      return _ErrorCard(message: _metricsError!, onRetry: _loadMetrics);
    }

    final metrics = _metrics;
    if (metrics == null) {
      return const _LoadingCard(label: 'Aucune métrique disponible.');
    }

    return Column(
      children: [
        _TokenUsageCard(metrics: metrics),
        const SizedBox(height: 14),
        LayoutBuilder(
          builder: (context, constraints) {
            final columns = constraints.maxWidth >= 760 ? 4 : 2;
            final cardWidth =
                (constraints.maxWidth - 14 * (columns - 1)) / columns;
            return Wrap(
              spacing: 14,
              runSpacing: 14,
              children: [
                SizedBox(
                  width: cardWidth,
                  child: _MetricCard(
                    icon: Icons.speed_rounded,
                    title: 'Latence p50',
                    value: _formatMilliseconds(metrics.p50LatencyMs),
                    accent: const Color(0xFF2488B8),
                    detail: 'temps médian',
                  ),
                ),
                SizedBox(
                  width: cardWidth,
                  child: _MetricCard(
                    icon: Icons.timer_outlined,
                    title: 'Latence p95',
                    value: _formatMilliseconds(metrics.p95LatencyMs),
                    accent: const Color(0xFF7657C8),
                    detail: '95 % des requêtes',
                  ),
                ),
                SizedBox(
                  width: cardWidth,
                  child: _MetricCard(
                    icon: Icons.bolt_rounded,
                    title: 'Premier token',
                    value: _formatMilliseconds(metrics.firstTokenAverageMs),
                    accent: const Color(0xFFB36B24),
                    detail: 'moyenne de démarrage',
                  ),
                ),
                SizedBox(
                  width: cardWidth,
                  child: _MetricCard(
                    icon: Icons.error_outline_rounded,
                    title: 'Taux d’erreur',
                    value: '${(metrics.errorRate * 100).toStringAsFixed(1)}%',
                    accent: const Color(0xFFE18A3B),
                    detail: '${metrics.failures} échec(s)',
                  ),
                ),
                SizedBox(
                  width: cardWidth,
                  child: _MetricCard(
                    icon: Icons.forum_outlined,
                    title: 'Requêtes',
                    value: _formatCount(metrics.requests),
                    accent: const Color(0xFF168A76),
                    detail: 'sur la période',
                  ),
                ),
              ],
            );
          },
        ),
        if (_metricsError != null) ...[
          const SizedBox(height: 10),
          _InlineError(message: _metricsError!, onRetry: _loadMetrics),
        ],
      ],
    );
  }

  Widget _buildEvaluationSection() {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        _buildSectionTitle(
          'Évaluation de l’agent',
          'Benchmark documentaire sur les questions de test du projet',
        ),
        const SizedBox(height: 12),
        Container(
          padding: const EdgeInsets.all(20),
          decoration: BoxDecoration(
            color: Colors.white,
            borderRadius: BorderRadius.circular(22),
            border: Border.all(color: const Color(0xFFE6EEEE)),
            boxShadow: [
              BoxShadow(
                color: const Color(0xFF24464A).withValues(alpha: 0.04),
                blurRadius: 16,
                offset: const Offset(0, 6),
              ),
            ],
          ),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Row(
                children: [
                  Container(
                    width: 42,
                    height: 42,
                    decoration: BoxDecoration(
                      color: const Color(0xFFE9F7F1),
                      borderRadius: BorderRadius.circular(14),
                    ),
                    child: const Icon(
                      Icons.fact_check_outlined,
                      color: Color(0xFF087F71),
                    ),
                  ),
                  const SizedBox(width: 12),
                  const Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(
                          'Qualité du retrieval RAG',
                          style: TextStyle(
                            color: Color(0xFF17323B),
                            fontWeight: FontWeight.w800,
                            fontSize: 15,
                          ),
                        ),
                        SizedBox(height: 3),
                        Text(
                          'Hit-rate · MRR · précision · rappel · mots-clés',
                          style: TextStyle(
                            color: Color(0xFF74848B),
                            fontSize: 11,
                          ),
                        ),
                      ],
                    ),
                  ),
                  if (_runningEvaluation)
                    const SizedBox(
                      width: 20,
                      height: 20,
                      child: CircularProgressIndicator(strokeWidth: 2),
                    ),
                ],
              ),
              const SizedBox(height: 18),
              if (_loadingReport && _report == null)
                const _LoadingCard(label: 'Chargement du dernier rapport…')
              else if (_reportError != null && _report == null)
                _ErrorCard(message: _reportError!, onRetry: _loadReport)
              else if (_report == null)
                const _NoReportCard()
              else
                _buildReport(_report!),
              if (_reportError != null && _report != null) ...[
                const SizedBox(height: 12),
                _InlineError(message: _reportError!, onRetry: _loadReport),
              ],
              const SizedBox(height: 18),
              Align(
                alignment: Alignment.centerRight,
                child: FilledButton.icon(
                  onPressed: _runningEvaluation ? null : _runEvaluation,
                  icon: _runningEvaluation
                      ? const SizedBox(
                          width: 17,
                          height: 17,
                          child: CircularProgressIndicator(
                            strokeWidth: 2,
                            color: Colors.white,
                          ),
                        )
                      : const Icon(Icons.play_arrow_rounded),
                  label: Text(
                    _runningEvaluation
                        ? 'Évaluation en cours…'
                        : 'Lancer le benchmark',
                  ),
                ),
              ),
            ],
          ),
        ),
      ],
    );
  }

  Widget _buildReport(EvaluationReport report) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Text(
          'Dernière exécution · ${_formatDate(report.generatedAt)}',
          style: const TextStyle(
            color: Color(0xFF74848B),
            fontSize: 12,
            fontWeight: FontWeight.w600,
          ),
        ),
        const SizedBox(height: 14),
        LayoutBuilder(
          builder: (context, constraints) {
            final columns = constraints.maxWidth >= 680 ? 3 : 2;
            final width = (constraints.maxWidth - 10 * (columns - 1)) / columns;
            return Wrap(
              spacing: 10,
              runSpacing: 10,
              children: [
                SizedBox(
                  width: width,
                  child: _EvaluationMetric(
                    title: 'Hit-rate',
                    value: _asPercent(report.hitRate),
                    color: const Color(0xFF168A76),
                  ),
                ),
                SizedBox(
                  width: width,
                  child: _EvaluationMetric(
                    title: 'MRR',
                    value: report.mrr.toStringAsFixed(2),
                    color: const Color(0xFF2488B8),
                  ),
                ),
                SizedBox(
                  width: width,
                  child: _EvaluationMetric(
                    title: 'Précision @k',
                    value: _asPercent(report.precisionAtK),
                    color: const Color(0xFF7657C8),
                  ),
                ),
                SizedBox(
                  width: width,
                  child: _EvaluationMetric(
                    title: 'Rappel',
                    value: _asPercent(report.recall),
                    color: const Color(0xFFD58A30),
                  ),
                ),
                SizedBox(
                  width: width,
                  child: _EvaluationMetric(
                    title: 'Couverture mots-clés',
                    value: _asPercent(report.keywordCoverage),
                    color: const Color(0xFF168A76),
                  ),
                ),
                SizedBox(
                  width: width,
                  child: _EvaluationMetric(
                    title: 'Latence moyenne',
                    value: _formatMilliseconds(report.meanLatencyMs),
                    color: const Color(0xFF526D7A),
                  ),
                ),
              ],
            );
          },
        ),
        const SizedBox(height: 12),
        Text(
          '${report.hits}/${report.questionCount} questions avec au moins '
          'un résultat attendu',
          style: const TextStyle(
            color: Color(0xFF536670),
            fontSize: 12,
            fontWeight: FontWeight.w600,
          ),
        ),
        if (report.results.isNotEmpty) ...[
          const SizedBox(height: 8),
          Theme(
            data: Theme.of(context).copyWith(
              dividerColor: Colors.transparent,
              splashColor: const Color(0xFF008C79).withValues(alpha: 0.06),
            ),
            child: ExpansionTile(
              tilePadding: EdgeInsets.zero,
              childrenPadding: EdgeInsets.zero,
              title: const Text(
                'Détail des questions testées',
                style: TextStyle(
                  color: Color(0xFF17323B),
                  fontWeight: FontWeight.w700,
                  fontSize: 13,
                ),
              ),
              children: report.results.map(_buildEvaluationQuestion).toList(),
            ),
          ),
        ],
      ],
    );
  }

  Widget _buildEvaluationQuestion(EvaluationQuestion question) {
    final color = question.hit
        ? const Color(0xFF168A76)
        : const Color(0xFFD66A55);
    return Container(
      margin: const EdgeInsets.only(bottom: 8),
      padding: const EdgeInsets.all(12),
      decoration: BoxDecoration(
        color: const Color(0xFFF6F9F9),
        borderRadius: BorderRadius.circular(14),
      ),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Icon(
            question.hit ? Icons.check_circle_rounded : Icons.cancel_rounded,
            color: color,
            size: 18,
          ),
          const SizedBox(width: 10),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  question.question,
                  style: const TextStyle(
                    color: Color(0xFF243E46),
                    fontWeight: FontWeight.w600,
                    fontSize: 12,
                  ),
                ),
                const SizedBox(height: 5),
                Text(
                  'Pages attendues : ${question.expectedPages.join(', ')}  ·  '
                  'retrouvées : ${question.retrievedPages.join(', ')}\n'
                  'Mots-clés : ${question.keywordsFound}/${question.keywordsTotal}  ·  '
                  '${_formatMilliseconds(question.latencyMs)}',
                  style: const TextStyle(
                    color: Color(0xFF74848B),
                    height: 1.45,
                    fontSize: 11,
                  ),
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }
}

class _TokenUsageCard extends StatelessWidget {
  const _TokenUsageCard({required this.metrics});

  final DashboardMetrics metrics;

  @override
  Widget build(BuildContext context) {
    final tokenTotal = metrics.totalTokens;
    const inputColor = Color(0xFF0A8C78);
    const outputColor = Color(0xFF6754C8);
    return Container(
      padding: const EdgeInsets.all(20),
      decoration: BoxDecoration(
        color: Colors.white,
        borderRadius: BorderRadius.circular(22),
        border: Border.all(color: const Color(0xFFE6EEEE)),
        boxShadow: [
          BoxShadow(
            color: const Color(0xFF24464A).withValues(alpha: 0.04),
            blurRadius: 16,
            offset: const Offset(0, 6),
          ),
        ],
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Container(
                width: 42,
                height: 42,
                decoration: BoxDecoration(
                  color: const Color(0xFFE9F7F1),
                  borderRadius: BorderRadius.circular(14),
                ),
                child: const Icon(
                  Icons.token_rounded,
                  color: Color(0xFF087F71),
                ),
              ),
              const SizedBox(width: 12),
              const Expanded(
                child: Text(
                  'Tokens utilisés',
                  style: TextStyle(
                    color: Color(0xFF526670),
                    fontSize: 13,
                    fontWeight: FontWeight.w700,
                  ),
                ),
              ),
              Text(
                '${metrics.periodDays} j',
                style: const TextStyle(
                  color: Color(0xFF71818A),
                  fontSize: 12,
                  fontWeight: FontWeight.w600,
                ),
              ),
            ],
          ),
          const SizedBox(height: 15),
          Text(
            _formatCount(metrics.totalTokens),
            style: const TextStyle(
              color: Color(0xFF17323B),
              fontSize: 32,
              height: 1,
              fontWeight: FontWeight.w900,
              letterSpacing: -0.8,
            ),
          ),
          const SizedBox(height: 14),
          ClipRRect(
            borderRadius: BorderRadius.circular(10),
            child: SizedBox(
              height: 8,
              child: tokenTotal == 0
                  ? const ColoredBox(color: Color(0xFFE7EEF0))
                  : Row(
                      children: [
                        if (metrics.inputTokens > 0)
                          Expanded(
                            flex: metrics.inputTokens,
                            child: Container(
                              key: const ValueKey('token-input-segment'),
                              color: inputColor,
                            ),
                          ),
                        if (metrics.outputTokens > 0)
                          Expanded(
                            flex: metrics.outputTokens,
                            child: Container(
                              key: const ValueKey('token-output-segment'),
                              color: outputColor,
                            ),
                          ),
                      ],
                    ),
            ),
          ),
          const SizedBox(height: 13),
          Row(
            children: [
              Expanded(
                child: _TokenLegend(
                  label: 'Entrée',
                  value: metrics.inputTokens,
                  color: inputColor,
                ),
              ),
              Expanded(
                child: _TokenLegend(
                  label: 'Sortie',
                  value: metrics.outputTokens,
                  color: outputColor,
                ),
              ),
            ],
          ),
        ],
      ),
    );
  }
}

class _TokenLegend extends StatelessWidget {
  const _TokenLegend({
    required this.label,
    required this.value,
    required this.color,
  });

  final String label;
  final int value;
  final Color color;

  @override
  Widget build(BuildContext context) {
    return Row(
      children: [
        Container(
          width: 9,
          height: 9,
          decoration: BoxDecoration(color: color, shape: BoxShape.circle),
        ),
        const SizedBox(width: 7),
        Text(
          '$label  ',
          style: const TextStyle(color: Color(0xFF71818A), fontSize: 12),
        ),
        Flexible(
          child: Text(
            _formatCount(value),
            overflow: TextOverflow.ellipsis,
            style: const TextStyle(
              color: Color(0xFF263F47),
              fontSize: 12,
              fontWeight: FontWeight.w800,
            ),
          ),
        ),
      ],
    );
  }
}

class _MetricCard extends StatelessWidget {
  const _MetricCard({
    required this.icon,
    required this.title,
    required this.value,
    required this.accent,
    required this.detail,
  });

  final IconData icon;
  final String title;
  final String value;
  final Color accent;
  final String detail;

  @override
  Widget build(BuildContext context) {
    return Container(
      constraints: const BoxConstraints(minHeight: 136),
      padding: const EdgeInsets.all(16),
      decoration: BoxDecoration(
        color: Colors.white,
        borderRadius: BorderRadius.circular(20),
        border: Border.all(color: const Color(0xFFE6EEEE)),
        boxShadow: [
          BoxShadow(
            color: const Color(0xFF24464A).withValues(alpha: 0.035),
            blurRadius: 14,
            offset: const Offset(0, 5),
          ),
        ],
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Icon(icon, size: 18, color: accent),
              const SizedBox(width: 7),
              Expanded(
                child: Text(
                  title,
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: const TextStyle(
                    color: Color(0xFF687A82),
                    fontSize: 12,
                    fontWeight: FontWeight.w600,
                  ),
                ),
              ),
            ],
          ),
          const SizedBox(height: 17),
          Text(
            value,
            maxLines: 1,
            overflow: TextOverflow.ellipsis,
            style: const TextStyle(
              color: Color(0xFF17323B),
              fontSize: 23,
              fontWeight: FontWeight.w900,
              letterSpacing: -0.4,
            ),
          ),
          const SizedBox(height: 3),
          Text(
            detail,
            style: const TextStyle(color: Color(0xFF87959B), fontSize: 11),
          ),
        ],
      ),
    );
  }
}

class _EvaluationMetric extends StatelessWidget {
  const _EvaluationMetric({
    required this.title,
    required this.value,
    required this.color,
  });

  final String title;
  final String value;
  final Color color;

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.all(12),
      decoration: BoxDecoration(
        color: const Color(0xFFF6F9F9),
        borderRadius: BorderRadius.circular(15),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            title,
            style: const TextStyle(color: Color(0xFF71818A), fontSize: 11),
          ),
          const SizedBox(height: 5),
          Text(
            value,
            style: TextStyle(
              color: color,
              fontSize: 18,
              fontWeight: FontWeight.w900,
            ),
          ),
        ],
      ),
    );
  }
}

class _NoReportCard extends StatelessWidget {
  const _NoReportCard();

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.all(16),
      decoration: BoxDecoration(
        color: const Color(0xFFF6F9F9),
        borderRadius: BorderRadius.circular(16),
      ),
      child: const Row(
        children: [
          Icon(Icons.hourglass_empty_rounded, color: Color(0xFF7A8B92)),
          SizedBox(width: 10),
          Expanded(
            child: Text(
              'Aucun rapport enregistré. Lancez le benchmark pour obtenir '
              'les premières mesures.',
              style: TextStyle(
                color: Color(0xFF62757D),
                fontSize: 12,
                height: 1.4,
              ),
            ),
          ),
        ],
      ),
    );
  }
}

class _LoadingCard extends StatelessWidget {
  const _LoadingCard({required this.label});

  final String label;

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.all(18),
      decoration: BoxDecoration(
        color: const Color(0xFFF6F9F9),
        borderRadius: BorderRadius.circular(16),
      ),
      child: Row(
        children: [
          const SizedBox(
            width: 18,
            height: 18,
            child: CircularProgressIndicator(strokeWidth: 2),
          ),
          const SizedBox(width: 12),
          Expanded(
            child: Text(
              label,
              style: const TextStyle(color: Color(0xFF62757D), fontSize: 12),
            ),
          ),
        ],
      ),
    );
  }
}

class _ErrorCard extends StatelessWidget {
  const _ErrorCard({required this.message, required this.onRetry});

  final String message;
  final VoidCallback onRetry;

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.all(14),
      decoration: BoxDecoration(
        color: const Color(0xFFFFF3EF),
        borderRadius: BorderRadius.circular(15),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            message,
            style: const TextStyle(color: Color(0xFF9D493C), fontSize: 12),
          ),
          TextButton.icon(
            onPressed: onRetry,
            icon: const Icon(Icons.refresh_rounded, size: 17),
            label: const Text('Réessayer'),
          ),
        ],
      ),
    );
  }
}

class _InlineError extends StatelessWidget {
  const _InlineError({required this.message, required this.onRetry});

  final String message;
  final VoidCallback onRetry;

  @override
  Widget build(BuildContext context) {
    return Row(
      children: [
        Expanded(
          child: Text(
            message,
            style: const TextStyle(color: Color(0xFF9D493C), fontSize: 11),
          ),
        ),
        TextButton(onPressed: onRetry, child: const Text('Réessayer')),
      ],
    );
  }
}

String _formatCount(int value) => value.toString().replaceAllMapped(
  RegExp(r'\B(?=(\d{3})+(?!\d))'),
  (_) => ' ',
);

String _formatMilliseconds(double value) => '${value.toStringAsFixed(0)} ms';

String _asPercent(double value) => '${(value * 100).toStringAsFixed(1)}%';

String _formatDate(DateTime value) {
  final date = value.toLocal();
  final day = date.day.toString().padLeft(2, '0');
  final month = date.month.toString().padLeft(2, '0');
  final hour = date.hour.toString().padLeft(2, '0');
  final minute = date.minute.toString().padLeft(2, '0');
  return '$day/$month/${date.year} à $hour:$minute';
}
