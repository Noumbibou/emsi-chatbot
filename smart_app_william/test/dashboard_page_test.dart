import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:smart_app_william/models/dashboard_models.dart';
import 'package:smart_app_william/screens/dashboard_page.dart';
import 'package:smart_app_william/services/chat_api.dart';

class FakeChatApi extends ChatApi {
  EvaluationReport report = _report();
  int runCount = 0;

  @override
  Future<DashboardMetrics> loadDashboardMetrics() async => DashboardMetrics(
    periodDays: 30,
    inputTokens: 1200,
    outputTokens: 300,
    totalTokens: 1500,
    requests: 8,
    failures: 1,
    errorRate: 0.125,
    p50LatencyMs: 420,
    p95LatencyMs: 980,
    firstTokenAverageMs: 160,
    lastRequestAt: DateTime.utc(2025, 1, 1),
  );

  @override
  Future<EvaluationReport?> loadLatestEvaluation() async => report;

  @override
  Future<EvaluationReport> runEvaluation() async {
    runCount++;
    report = _report(hitRate: 1);
    return report;
  }
}

EvaluationReport _report({double hitRate = 0.8}) => EvaluationReport(
  generatedAt: DateTime.utc(2025, 1, 1),
  questionCount: 5,
  hits: hitRate == 1 ? 5 : 4,
  hitRate: hitRate,
  mrr: 0.75,
  precisionAtK: 0.6,
  recall: 0.8,
  keywordCoverage: 0.7,
  meanLatencyMs: 210,
  results: const [],
);

void main() {
  testWidgets('dashboard displays usage metrics and can relaunch evaluation', (
    tester,
  ) async {
    tester.view.physicalSize = const Size(800, 1800);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    final api = FakeChatApi();
    await tester.pumpWidget(MaterialApp(home: DashboardPage(api: api)));
    await tester.pumpAndSettle();

    expect(find.text('Tokens utilisés'), findsOneWidget);
    expect(find.text('1 500'), findsOneWidget);
    expect(find.text('Qualité du retrieval RAG'), findsOneWidget);
    expect(find.text('80.0%'), findsNWidgets(2));
    final inputSegment = tester.widget<Container>(
      find.byKey(const ValueKey('token-input-segment')),
    );
    final outputSegment = tester.widget<Container>(
      find.byKey(const ValueKey('token-output-segment')),
    );
    expect(inputSegment.color, const Color(0xFF0A8C78));
    expect(outputSegment.color, const Color(0xFF6754C8));
    expect(inputSegment.color, isNot(outputSegment.color));

    await tester.tap(find.text('Lancer le benchmark'));
    await tester.pumpAndSettle();

    expect(api.runCount, 1);
    expect(find.text('100.0%'), findsOneWidget);
  });
}
