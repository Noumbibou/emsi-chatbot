class DashboardMetrics {
  final int periodDays;
  final int inputTokens;
  final int outputTokens;
  final int totalTokens;
  final int requests;
  final int failures;
  final double errorRate;
  final double p50LatencyMs;
  final double p95LatencyMs;
  final double firstTokenAverageMs;
  final DateTime? lastRequestAt;

  const DashboardMetrics({
    required this.periodDays,
    required this.inputTokens,
    required this.outputTokens,
    required this.totalTokens,
    required this.requests,
    required this.failures,
    required this.errorRate,
    required this.p50LatencyMs,
    required this.p95LatencyMs,
    required this.firstTokenAverageMs,
    required this.lastRequestAt,
  });

  factory DashboardMetrics.fromJson(Map<String, dynamic> json) {
    final tokens = json['tokens'] as Map<String, dynamic>;
    final latency = json['latency_ms'] as Map<String, dynamic>;
    final lastRequest = json['last_request_at'] as String?;
    return DashboardMetrics(
      periodDays: (json['period_days'] as num).toInt(),
      inputTokens: (tokens['input'] as num).toInt(),
      outputTokens: (tokens['output'] as num).toInt(),
      totalTokens: (tokens['total'] as num).toInt(),
      requests: (json['requests'] as num).toInt(),
      failures: (json['failures'] as num).toInt(),
      errorRate: (json['error_rate'] as num).toDouble(),
      p50LatencyMs: (latency['p50'] as num).toDouble(),
      p95LatencyMs: (latency['p95'] as num).toDouble(),
      firstTokenAverageMs: (latency['first_token_average'] as num).toDouble(),
      lastRequestAt: lastRequest == null ? null : DateTime.parse(lastRequest),
    );
  }
}

class EvaluationReport {
  final DateTime generatedAt;
  final int questionCount;
  final int hits;
  final double hitRate;
  final double mrr;
  final double precisionAtK;
  final double recall;
  final double keywordCoverage;
  final double meanLatencyMs;
  final List<EvaluationQuestion> results;

  const EvaluationReport({
    required this.generatedAt,
    required this.questionCount,
    required this.hits,
    required this.hitRate,
    required this.mrr,
    required this.precisionAtK,
    required this.recall,
    required this.keywordCoverage,
    required this.meanLatencyMs,
    required this.results,
  });

  factory EvaluationReport.fromJson(Map<String, dynamic> json) {
    final summary = json['summary'] as Map<String, dynamic>;
    return EvaluationReport(
      generatedAt: DateTime.parse(json['generated_at'] as String),
      questionCount: (summary['questions'] as num).toInt(),
      hits: (summary['hits'] as num).toInt(),
      hitRate: (summary['hit_rate'] as num).toDouble(),
      mrr: (summary['mrr'] as num).toDouble(),
      precisionAtK: (summary['precision_at_k'] as num).toDouble(),
      recall: (summary['recall'] as num).toDouble(),
      keywordCoverage: (summary['keyword_coverage'] as num).toDouble(),
      meanLatencyMs: (summary['mean_latency_ms'] as num).toDouble(),
      results: (json['results'] as List<dynamic>? ?? const [])
          .map(
            (row) => EvaluationQuestion.fromJson(row as Map<String, dynamic>),
          )
          .toList(),
    );
  }
}

class EvaluationQuestion {
  final String id;
  final String question;
  final bool hit;
  final List<int> expectedPages;
  final List<int> retrievedPages;
  final int keywordsFound;
  final int keywordsTotal;
  final double latencyMs;

  const EvaluationQuestion({
    required this.id,
    required this.question,
    required this.hit,
    required this.expectedPages,
    required this.retrievedPages,
    required this.keywordsFound,
    required this.keywordsTotal,
    required this.latencyMs,
  });

  factory EvaluationQuestion.fromJson(Map<String, dynamic> json) =>
      EvaluationQuestion(
        id: json['id'] as String,
        question: json['question'] as String,
        hit: json['hit'] as bool,
        expectedPages: (json['expected_pages'] as List<dynamic>)
            .map((page) => (page as num).toInt())
            .toList(),
        retrievedPages: (json['retrieved_pages'] as List<dynamic>)
            .map((page) => (page as num).toInt())
            .toList(),
        keywordsFound: (json['keywords_found'] as num).toInt(),
        keywordsTotal: (json['keywords_total'] as num).toInt(),
        latencyMs: (json['latency_ms'] as num).toDouble(),
      );
}
